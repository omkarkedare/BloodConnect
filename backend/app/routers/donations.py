import hashlib
import hmac
import re
from datetime import date, datetime, timezone
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_donor_user, get_current_active_user, get_optional_current_user
from app.core.rate_limiter import rate_limit_certificate_verification
from app.database.database import get_db
from app.models.user import User
from app.models.donation_record import DonationRecord
from app.schemas.donation import (
    DonationRecordCreate,
    DonationRecordModel,
    DonationCertificateResponse,
    PublicCertificateVerificationResponse,
)
from app.schemas.donor import DonorAchievementsResponse
from app.services.achievements import calculate_donor_achievements
from app.models.notification import Notification
from app.utils.enums import DonationStatus, NotificationType, UserRole

router = APIRouter()


def generate_certificate_id(
    donation_id: int,
    donor_id: int,
    donation_date: str,
    secret_key: Optional[str] = None,
) -> str:
    """
    Generate a stable, tamper-resistant, collision-free Certificate ID.
    Derived deterministically via HMAC-SHA256 using the platform's active SECRET_KEY.
    Format: BC-CERT-{YYYYMMDD}-{DONATION_ID:05d}-{CHECKSUM:8s}
    """
    key = (secret_key or settings.SECRET_KEY).encode("utf-8")
    message = f"BC-CERT:{donation_id}:{donor_id}:{donation_date}".encode("utf-8")
    digest = hmac.new(key, message, hashlib.sha256).hexdigest().upper()
    date_compact = str(donation_date).replace("-", "")
    short_checksum = digest[:8]
    return f"BC-CERT-{date_compact}-{donation_id:05d}-{short_checksum}"


def mask_donor_name(name: Optional[str]) -> str:
    """
    Privacy-mask donor name for unauthenticated public viewers.
    Preserves initial grapheme/character of each token and masks remaining characters.
    Handles English, Devanagari (Hindi/Marathi), and other multilingual scripts.
    Example: 'John Alexander Doe' -> 'J*** A*** D***'
             'ओंकार केदारे' -> 'ओ*** के***'
    """
    if not name or not name.strip():
        return "V**** D****"

    tokens = name.strip().split()
    masked = []
    for t in tokens:
        if len(t) <= 1:
            masked.append(t)
        else:
            masked.append(f"{t[0]}***")
    return " ".join(masked)


def is_valid_certificate_hmac(
    provided_cert_id: str,
    donation_id: int,
    donor_id: int,
    donation_date: str,
) -> bool:
    """
    Verify HMAC checksum with active SECRET_KEY, falling back to
    historical PREVIOUS_SECRET_KEYS for safe zero-downtime key rotation.
    Uses constant-time comparison to eliminate timing side-channels.
    """
    try:
        # 1. Primary check against active SECRET_KEY
        expected_active = generate_certificate_id(
            donation_id, donor_id, donation_date, secret_key=settings.SECRET_KEY
        )
        if hmac.compare_digest(provided_cert_id.upper(), expected_active.upper()):
            return True

        # 2. Historical fallback against rotated previous keys (if configured)
        for past_key in settings.previous_secret_keys_list:
            expected_past = generate_certificate_id(
                donation_id, donor_id, donation_date, secret_key=past_key
            )
            if hmac.compare_digest(provided_cert_id.upper(), expected_past.upper()):
                return True
    except Exception:
        return False

    return False


def extract_verification_details(notes: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """
    Extract reference number and audit verification timestamp from donation notes if available.
    """
    if not notes:
        return None, None
    ref_match = re.search(r"Ref:\s*([^\s\]]+)", notes)
    verified_at_match = re.search(r"Verified on\s+([0-9\-]+ [0-9:]+ UTC)", notes)
    ref = ref_match.group(1) if ref_match else None
    verified_at = verified_at_match.group(1) if verified_at_match else None
    return ref, verified_at


@router.get("/me", response_model=list[DonationRecordModel])
def get_my_donations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_donor_user),
) -> Any:
    """Get all donations for the current donor."""
    return db.query(DonationRecord).filter(DonationRecord.donor_id == current_user.id).all()


@router.get("/achievements", response_model=DonorAchievementsResponse)
def get_my_donation_achievements(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_donor_user),
) -> Any:
    """Get the current donor's earned badges and milestone progress from verified donations."""
    return calculate_donor_achievements(current_user.id, db)


MAX_CERTIFICATE_ID_LEN = 64
CERTIFICATE_ID_REGEX = re.compile(r"^BC-CERT-(\d{8})-(\d{1,7})-([A-Fa-f0-9]{8})$")


def _resolve_donation_centre(db: Session, donation: DonationRecord):
    from app.models.blood_centre import BloodCentre

    if donation.centre_id:
        c = db.query(BloodCentre).filter(BloodCentre.id == donation.centre_id).first()
        if c:
            return c
    if donation.hospital_name:
        return db.query(BloodCentre).filter(BloodCentre.name == donation.hospital_name).first()
    return None


def _is_centre_staff_for_donation(db: Session, user: User, donation: DonationRecord) -> bool:
    """Return True when user is an active, approved blood centre staff member for this donation's centre."""
    from app.models.blood_centre import BloodCentreStaff
    from app.utils.enums import BloodCentreStatus

    if user.role != UserRole.BLOOD_CENTRE.value or not user.is_active:
        return False
    staff = (
        db.query(BloodCentreStaff)
        .filter(BloodCentreStaff.user_id == user.id, BloodCentreStaff.is_active == True)
        .first()
    )
    if not staff or not staff.centre or not staff.centre.is_active:
        return False
    if staff.centre.status != BloodCentreStatus.APPROVED.value:
        return False
    return bool(
        (donation.centre_id is not None and donation.centre_id == staff.centre_id)
        or (donation.hospital_name and donation.hospital_name == staff.centre.name)
    )


def verify_certificate_record(
    certificate_id: str,
    db: Session,
    current_user: Optional[User] = None,
    verify_name: Optional[str] = None,
) -> PublicCertificateVerificationResponse:
    """
    Publicly verify the authenticity of a BloodConnect appreciation certificate.
    Applies privacy data minimization, rate limiting, and zero-leakage uniform rejection.
    """
    cleaned_id = (certificate_id or "").strip()
    if not cleaned_id or len(cleaned_id) > MAX_CERTIFICATE_ID_LEN:
        return PublicCertificateVerificationResponse(
            is_valid=False,
            certificate_id=cleaned_id[:MAX_CERTIFICATE_ID_LEN],
            message="Certificate not found or could not be verified.",
        )

    match = CERTIFICATE_ID_REGEX.match(cleaned_id)
    if not match:
        return PublicCertificateVerificationResponse(
            is_valid=False,
            certificate_id=cleaned_id,
            message="Certificate not found or could not be verified.",
        )

    date_compact, donation_id_str, _ = match.groups()
    try:
        donation_id = int(donation_id_str)
    except ValueError:
        return PublicCertificateVerificationResponse(
            is_valid=False,
            certificate_id=cleaned_id,
            message="Certificate not found or could not be verified.",
        )

    donation = db.query(DonationRecord).filter(DonationRecord.id == donation_id).first()
    if not donation:
        # Uniform failure message — do NOT reveal whether donation ID exists
        return PublicCertificateVerificationResponse(
            is_valid=False,
            certificate_id=cleaned_id,
            message="Certificate not found or could not be verified.",
        )

    status_val = donation.status.value if hasattr(donation.status, "value") else str(donation.status)
    if status_val.lower() != DonationStatus.VERIFIED.value.lower():
        # Uniform failure message — do NOT reveal if pending or rejected
        return PublicCertificateVerificationResponse(
            is_valid=False,
            certificate_id=cleaned_id,
            message="Certificate not found or could not be verified.",
        )

    # Re-compute & validate HMAC with key-rotation tolerance
    if not is_valid_certificate_hmac(cleaned_id, donation.id, donation.donor_id, str(donation.donation_date)):
        return PublicCertificateVerificationResponse(
            is_valid=False,
            certificate_id=cleaned_id,
            message="Certificate not found or could not be verified.",
        )

    donor_user = donation.donor if hasattr(donation, "donor") and donation.donor else db.query(User).filter(User.id == donation.donor_id).first()
    raw_donor_name = donor_user.full_name if donor_user else "Valued Blood Donor"
    masked_name = mask_donor_name(raw_donor_name)
    bg_val = donation.blood_group.value if hasattr(donation.blood_group, "value") else str(donation.blood_group)

    # Check if request is authenticated as owner donor, admin, or owning blood centre staff
    is_authenticated_viewer = False
    if current_user:
        is_owner = (donation.donor_id == current_user.id)
        is_admin = (
            current_user.role == UserRole.ADMIN.value
            and bool(current_user.is_active)
            and bool(current_user.is_verified)
        )
        is_centre_staff = _is_centre_staff_for_donation(db, current_user, donation)
        if is_owner or is_admin or is_centre_staff:
            is_authenticated_viewer = True

    # Check optional name verification request (by holder of certificate)
    name_matched = None
    if verify_name and verify_name.strip():
        norm_input = re.sub(r"\s+", " ", verify_name.strip().lower())
        norm_record = re.sub(r"\s+", " ", raw_donor_name.strip().lower())
        name_matched = (norm_input == norm_record)

    expected_cert_id = donation.certificate_id or generate_certificate_id(donation.id, donation.donor_id, str(donation.donation_date))
    centre = _resolve_donation_centre(db, donation)
    from app.services.achievements import calculate_badge_for_donation
    badge = calculate_badge_for_donation(donation.donor_id, donation, db)

    # PRIVACY DATA MINIMIZATION:
    # Full unmasked details only for authenticated owner or admin
    if is_authenticated_viewer:
        ref_num, verified_at = extract_verification_details(donation.notes)
        return PublicCertificateVerificationResponse(
            is_valid=True,
            certificate_id=expected_cert_id,
            status=DonationStatus.VERIFIED.value,
            donor_name=raw_donor_name,
            donor_name_masked=masked_name,
            blood_group=bg_val,
            units_donated=donation.units_donated or 1,
            donation_date=donation.donation_date,
            hospital_name=donation.hospital_name,
            verification_reference=ref_num,
            verified_at=verified_at,
            issuer="BloodConnect Blood Donor Management System",
            centre_name=centre.name if centre else donation.hospital_name,
            centre_address=centre.address if centre else None,
            centre_city=centre.city if centre else None,
            centre_state=centre.state if centre else None,
            earned_badge_id=badge["id"] if badge else None,
            earned_badge_name=badge["name"] if badge else None,
            earned_badge_threshold=badge["threshold"] if badge else None,
            is_authenticated_view=True,
            name_verified=True,
            message="Certificate is authentic and officially verified by BloodConnect.",
        )

    # Public unauthenticated viewer: Minimized PII
    display_name = raw_donor_name if name_matched is True else masked_name
    msg = (
        "Certificate is authentic and donor name successfully verified."
        if name_matched is True
        else (
            "Certificate is authentic, but provided name does not match registry records."
            if name_matched is False
            else "Certificate is authentic and officially verified by BloodConnect."
        )
    )

    return PublicCertificateVerificationResponse(
        is_valid=True,
        certificate_id=expected_cert_id,
        status=DonationStatus.VERIFIED.value,
        donor_name=display_name,
        donor_name_masked=masked_name,
        blood_group=bg_val,
        units_donated=donation.units_donated or 1,
        donation_date=donation.donation_date,
        hospital_name=None,               # Withheld from public for privacy
        verification_reference=None,      # Withheld from public for privacy
        verified_at=None,                 # Withheld from public for privacy
        issuer="BloodConnect Blood Donor Management System",
        centre_name=centre.name if centre else None,
        centre_address=centre.address if centre else None,
        centre_city=centre.city if centre else None,
        centre_state=centre.state if centre else None,
        earned_badge_id=badge["id"] if badge else None,
        earned_badge_name=badge["name"] if badge else None,
        earned_badge_threshold=badge["threshold"] if badge else None,
        is_authenticated_view=False,
        name_verified=name_matched,
        message=msg,
    )


@router.get("/verify/{certificate_id}", response_model=PublicCertificateVerificationResponse)
def verify_certificate_public(
    certificate_id: str,
    name: Optional[str] = Query(None, description="Optional donor name printed on certificate to verify match"),
    request: Request = None,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user),
    _rate_limit: None = Depends(rate_limit_certificate_verification),
) -> Any:
    """
    Public endpoint to verify the authenticity of a BloodConnect donation certificate.
    Rate-limited, privacy-hardened, and protected against certificate enumeration.
    """
    return verify_certificate_record(certificate_id, db, current_user=current_user, verify_name=name)


@router.get("/certificates/verify/{certificate_id}", response_model=PublicCertificateVerificationResponse)
def verify_certificate_public_alias(
    certificate_id: str,
    name: Optional[str] = Query(None, description="Optional donor name printed on certificate to verify match"),
    request: Request = None,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_current_user),
    _rate_limit: None = Depends(rate_limit_certificate_verification),
) -> Any:
    """
    Alias public endpoint for certificate verification.
    Rate-limited and privacy-hardened.
    """
    return verify_certificate_record(certificate_id, db, current_user=current_user, verify_name=name)


@router.get("/{donation_id}/certificate", response_model=DonationCertificateResponse)
def get_donation_certificate(
    donation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """
    Get the official appreciation certificate for a verified blood donation.
    Authorized for the owning donor or administrators only.
    """
    donation = db.query(DonationRecord).filter(DonationRecord.id == donation_id).first()
    if not donation:
        raise HTTPException(status_code=404, detail="Donation record not found.")

    # Authorization: Owning donor, verified admin, or approved blood centre staff for this donation
    is_owner = (donation.donor_id == current_user.id and current_user.role == UserRole.DONOR.value)
    is_admin = (
        current_user.role == UserRole.ADMIN.value
        and bool(current_user.is_active)
        and bool(current_user.is_verified)
    )
    is_centre_staff = _is_centre_staff_for_donation(db, current_user, donation)
    if not (is_owner or is_admin or is_centre_staff):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view or download this certificate.",
        )

    # Verification status check
    status_val = donation.status.value if hasattr(donation.status, "value") else str(donation.status)
    if status_val.lower() != DonationStatus.VERIFIED.value.lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Appreciation certificates can only be issued for verified donations.",
        )

    donor_user = donation.donor if hasattr(donation, "donor") and donation.donor else db.query(User).filter(User.id == donation.donor_id).first()
    donor_name = donor_user.full_name if donor_user else "Valued Blood Donor"

    verifier_user = donation.verifier if hasattr(donation, "verifier") and donation.verifier else None
    verifier_display_name = verifier_user.full_name if verifier_user else "Authorized Medical Admin"
    verifier_name = verifier_display_name
    centre = _resolve_donation_centre(db, donation)
    if centre and verifier_user:
        verifier_name = f"{centre.name} ({verifier_user.full_name})"
    elif centre:
        verifier_name = centre.name

    from app.services.achievements import calculate_badge_for_donation
    badge = calculate_badge_for_donation(donation.donor_id, donation, db)

    ref_num, verified_at = extract_verification_details(donation.notes)

    cert_id = donation.certificate_id
    if not cert_id:
        locked = (
            db.query(DonationRecord)
            .filter(DonationRecord.id == donation.id)
            .with_for_update()
            .first()
        )
        if locked and locked.certificate_id:
            cert_id = locked.certificate_id
        else:
            cert_id = generate_certificate_id(
                donation_id=donation.id,
                donor_id=donation.donor_id,
                donation_date=str(donation.donation_date),
            )
            if locked:
                locked.certificate_id = cert_id
                db.add(locked)
                db.commit()
                db.refresh(locked)
                donation = locked

    bg_val = donation.blood_group.value if hasattr(donation.blood_group, "value") else str(donation.blood_group)
    from app.core.config import settings
    from urllib.parse import quote
    app_base = (settings.APP_URL or "").strip().rstrip("/")
    ver_url = f"{app_base}/verify-certificate/{quote(cert_id)}" if app_base else f"/verify-certificate/{quote(cert_id)}"

    return DonationCertificateResponse(
        certificate_id=cert_id,
        donation_id=donation.id,
        donor_id=donation.donor_id,
        donor_name=donor_name,
        blood_group=bg_val,
        units_donated=donation.units_donated or 1,
        donation_date=donation.donation_date,
        hospital_name=centre.name if centre else donation.hospital_name,
        verification_reference=ref_num,
        verifier_name=verifier_name,
        verifier_display_name=verifier_display_name,
        verified_at=verified_at,
        issued_at=datetime.now(timezone.utc),
        issuer="BloodConnect Blood Donor Management System",
        centre_name=centre.name if centre else donation.hospital_name,
        centre_address=centre.address if centre else None,
        centre_city=centre.city if centre else None,
        centre_state=centre.state if centre else None,
        earned_badge_id=badge["id"] if badge else None,
        earned_badge_name=badge["name"] if badge else None,
        earned_badge_threshold=badge["threshold"] if badge else None,
        verification_url=ver_url,
    )

@router.post("/", response_model=DonationRecordModel)
def finalize_donation(
    *,
    db: Session = Depends(get_db),
    donation_in: DonationRecordCreate,
    current_user: User = Depends(get_current_donor_user),
) -> Any:
    """
    Record an actual finalized donation awaiting admin verification.

    Audits for commitment conflicts and safety violations (cooldown, pending verification,
    review-required, conflicting accepted commitment). Actual donation records are ALWAYS
    preserved in PENDING status with a safety-violation review marker and repeat-donation lock
    rather than discarding evidence of a physical donation.
    """
    from app.models.blood_request import BloodRequest
    from app.models.donor_profile import DonorProfile
    from app.models.donor_response import DonorResponse
    from app.services.donor_eligibility import (
        evaluate_donor_eligibility,
        lock_donor_for_eligibility_update,
    )
    from app.utils.enums import RequestStatus, ResponseStatus

    if donation_in.donor_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only record donations for your own donor account.",
        )

    if donation_in.units_donated < 1:
        raise HTTPException(status_code=400, detail="Units donated must be at least 1.")

    if donation_in.donation_date > date.today():
        raise HTTPException(
            status_code=400,
            detail="FUTURE_DATE_NOT_ALLOWED: Donation date cannot be in the future.",
        )

    lock_donor_for_eligibility_update(
        donor_id=current_user.id,
        db=db,
        request_id=donation_in.request_id,
    )

    profile = db.query(DonorProfile).filter(DonorProfile.user_id == current_user.id).first()
    if profile and profile.date_of_birth:
        dob = profile.date_of_birth
        if isinstance(dob, datetime):
            dob = dob.date()
        if donation_in.donation_date < dob:
            raise HTTPException(
                status_code=400,
                detail="INVALID_DONATION_DATE: Donation date cannot be earlier than date of birth.",
            )

    blood_req = None
    if donation_in.request_id is not None:
        blood_req = db.query(BloodRequest).filter(BloodRequest.id == donation_in.request_id).first()
        if not blood_req:
            raise HTTPException(status_code=404, detail="Blood request not found.")

        accepted_resp = db.query(DonorResponse).filter(
            DonorResponse.request_id == donation_in.request_id,
            DonorResponse.donor_id == current_user.id,
            DonorResponse.status == ResponseStatus.ACCEPTED.value,
        ).first()
        if not accepted_resp:
            raise HTTPException(
                status_code=400,
                detail="COMMITMENT_MISMATCH: You can only link a donation to a blood request where your response was accepted.",
            )

        existing_for_req = db.query(DonationRecord).filter(
            DonationRecord.donor_id == current_user.id,
            DonationRecord.request_id == donation_in.request_id,
            DonationRecord.status != DonationStatus.REJECTED.value,
        ).first()
        if existing_for_req:
            raise HTTPException(
                status_code=400,
                detail="A donation record already exists for this blood request.",
            )

    # Audit eligibility both as of today and as of the recorded donation_date,
    # and explicitly check for conflicts with any accepted commitment on another request.
    eligibility_today = evaluate_donor_eligibility(
        current_user,
        db,
        allow_request_id=donation_in.request_id,
    )
    eligibility_on_date = evaluate_donor_eligibility(
        current_user,
        db,
        as_of_date=donation_in.donation_date,
        allow_request_id=donation_in.request_id,
    )

    safety_violations: List[str] = []
    if not eligibility_today.is_profile_complete:
        safety_violations.append("Incomplete donor profile")
    if eligibility_today.pending_verification:
        safety_violations.append("Another donation record is awaiting admin verification")
    if eligibility_today.active_commitment:
        # Distinguish conflicting accepted commitment vs pending response
        other_accepted = (
            db.query(DonorResponse)
            .filter(
                DonorResponse.donor_id == current_user.id,
                DonorResponse.status == ResponseStatus.ACCEPTED.value,
                DonorResponse.request_id != donation_in.request_id
                if donation_in.request_id is not None
                else True,
            )
            .all()
        )
        if other_accepted:
            req_ids = ", ".join(f"#{r.request_id}" for r in other_accepted)
            safety_violations.append(f"Conflicting accepted commitment on request(s) {req_ids}")
        else:
            safety_violations.append("Active concurrent response commitment exists")
    if eligibility_today.review_required or eligibility_on_date.review_required:
        reason = (
            eligibility_today.reasons[0]
            if eligibility_today.review_required and eligibility_today.reasons
            else (eligibility_on_date.reasons[0] if eligibility_on_date.reasons else "Eligibility review required")
        )
        safety_violations.append(reason)
    if eligibility_today.in_cooldown or eligibility_on_date.in_cooldown:
        reason = (
            eligibility_on_date.reasons[0]
            if eligibility_on_date.in_cooldown and eligibility_on_date.reasons
            else (eligibility_today.reasons[0] if eligibility_today.reasons else "Cooldown interval violated")
        )
        safety_violations.append(f"Cooldown safety violation: {reason}")

    notes_clean = donation_in.notes.strip() if donation_in.notes else None
    if safety_violations:
        violation_tag = f"[SAFETY_VIOLATION_REVIEW_REQUIRED: {'; '.join(safety_violations)}]"
        notes_clean = f"{notes_clean}\n{violation_tag}" if notes_clean else violation_tag

    db_donation = DonationRecord(
        donor_id=current_user.id,
        request_id=donation_in.request_id,
        blood_group=donation_in.blood_group.value,
        units_donated=donation_in.units_donated,
        donation_date=donation_in.donation_date,
        hospital_name=donation_in.hospital_name,
        notes=notes_clean,
        status=DonationStatus.PENDING.value,
    )
    db.add(db_donation)

    # Notify donor (pending_verification immediately blocks repeat donations)
    if safety_violations:
        donor_notif = Notification(
            user_id=current_user.id,
            type=NotificationType.SYSTEM.value,
            title="Donation Recorded — Safety Review Required",
            message=(
                "Your donation record has been preserved for administrative review due to a safety or "
                "commitment conflict. Repeat donations are locked until verification is completed."
            ),
            link="/donor/donations",
        )
        db.add(donor_notif)

        admin_users = db.query(User).filter(
            User.role == UserRole.ADMIN.value,
            User.is_active == True,
            User.is_verified == True,
        ).all()
        for adm in admin_users:
            db.add(
                Notification(
                    user_id=adm.id,
                    type=NotificationType.SYSTEM.value,
                    title="Safety Violation Donation Needs Review",
                    message=(
                        f"Donor #{current_user.id} recorded a donation on {donation_in.donation_date.isoformat()} "
                        f"with safety flag(s): {'; '.join(safety_violations)}."
                    ),
                    link="/admin/donations?status=pending",
                )
            )
    else:
        donor_notif = Notification(
            user_id=current_user.id,
            type=NotificationType.SYSTEM.value,
            title="Donation Recorded (Pending Verification)",
            message=f"Your donation of {donation_in.units_donated} unit(s) of {donation_in.blood_group.value} blood has been recorded and is awaiting admin verification.",
            link="/donor/donations",
        )
        db.add(donor_notif)

    if blood_req is not None:
        blood_req.status = RequestStatus.FULFILLED.value
        req_notification = Notification(
            user_id=blood_req.requester_id,
            type=NotificationType.SYSTEM.value,
            title="Donation Finalized",
            message=f"A donation of {donation_in.units_donated} units of {donation_in.blood_group.value} blood has been finalized for your request.",
            link=f"/requester/requests/{blood_req.id}",
        )
        db.add(req_notification)

    db.commit()
    db.refresh(db_donation)
    return db_donation
