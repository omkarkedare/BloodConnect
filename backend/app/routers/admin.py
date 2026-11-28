from datetime import date, datetime, timezone
from typing import Any, List, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.core.deps import get_current_admin_user
from app.database.database import get_db
from app.models.user import User
from app.models.blood_request import BloodRequest
from app.models.donor_profile import DonorProfile
from app.models.donor_response import DonorResponse
from app.models.donation_record import DonationRecord
from app.models.notification import Notification
from app.schemas.user import UserResponse
from app.schemas.blood_request import BloodRequestResponse
from app.schemas.donor import DonorProfileResponse, AdminDonorResponse
from app.schemas.response import DonorResponseModel
from app.schemas.donation import (
    DonationRecordModel,
    DonationVerificationCreate,
    DonationRejectionCreate,
    AdminDonationRecordResponse,
)
from app.services.donor_eligibility import (
    evaluate_donor_eligibility,
    sync_donor_last_donation_date,
)
from app.utils.enums import UserRole, RequestStatus, DonationStatus, NotificationType, EligibilityStatus

router = APIRouter()

class UserStatusUpdate(BaseModel):
    is_active: bool

@router.get("/users", response_model=List[UserResponse])
def get_all_users(
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """Retrieve all users."""
    return db.query(User).all()

@router.put("/users/{user_id}/status", response_model=UserResponse)
def update_user_status(
    user_id: int,
    status_in: UserStatusUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """Activate or deactivate a user."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    user.is_active = status_in.is_active
    db.commit()
    db.refresh(user)
    return user

@router.get("/requests", response_model=List[BloodRequestResponse])
def get_all_requests(
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """Retrieve all blood requests."""
    return db.query(BloodRequest).all()

@router.get("/donors", response_model=List[AdminDonorResponse])
def get_all_donors(
    limit: Optional[int] = Query(default=None, description="Limit result count"),
    skip: int = Query(default=0, ge=0, description="Offset result count"),
    has_profile: Optional[bool] = Query(default=None, description="Filter by profile completion status"),
    blood_group: Optional[str] = Query(default=None, description="Filter by blood group"),
    cooldown_status: Optional[str] = Query(
        default=None,
        description="Filter by cooldown/eligibility status (eligible, in_cooldown, pending_verification, active_commitment, review_required, incomplete_profile)",
    ),
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """
    Retrieve all registered donors (including those without completed profiles)
    enriched with centralized cooldown and repeat-donation eligibility status.
    """
    query = (
        db.query(User, DonorProfile)
        .outerjoin(DonorProfile, User.id == DonorProfile.user_id)
        .filter(User.role == UserRole.DONOR.value)
        .order_by(User.created_at.desc())
    )

    results = query.all()

    donor_list = []
    for user, profile in results:
        has_completed = profile is not None
        if has_profile is not None and has_completed != has_profile:
            continue

        bg_val = None
        if profile and profile.blood_group:
            bg_val = (
                profile.blood_group.value
                if hasattr(profile.blood_group, "value")
                else str(profile.blood_group)
            )

        if blood_group and bg_val != blood_group:
            continue

        eligibility = evaluate_donor_eligibility(user, db)
        if cooldown_status and eligibility.eligibility_status != cooldown_status:
            continue

        gender_val = None
        if profile and profile.gender:
            gender_val = (
                profile.gender.value
                if hasattr(profile.gender, "value")
                else str(profile.gender)
            )

        effective_last_date = eligibility.latest_donation_date or (
            profile.last_donation_date if profile else None
        )

        donor_list.append(
            AdminDonorResponse(
                id=user.id,
                user_id=user.id,
                profile_id=profile.id if profile else None,
                full_name=user.full_name,
                email=user.email,
                phone=user.phone,
                role=user.role.value if hasattr(user.role, "value") else str(user.role),
                is_active=user.is_active,
                has_completed_profile=has_completed,
                blood_group=bg_val,
                date_of_birth=profile.date_of_birth if profile else None,
                gender=gender_val,
                city=profile.city if profile else None,
                state=profile.state if profile else None,
                is_available=profile.is_available if profile else False,
                last_donation_date=effective_last_date,
                donation_history_status=eligibility.donation_history_status,
                eligibility_status=eligibility.eligibility_status,
                is_eligible=eligibility.is_eligible,
                is_first_time_donor=eligibility.is_first_time_donor,
                requires_history_confirmation=eligibility.requires_history_confirmation,
                has_verified_history=eligibility.has_verified_history,
                cooldown_days=eligibility.cooldown_days,
                days_remaining=eligibility.days_remaining,
                next_eligible_date=eligibility.next_eligible_date,
                latest_donation_source=eligibility.latest_donation_source,
                eligibility_reason=eligibility.reasons[0] if eligibility.reasons else None,
                created_at=user.created_at,
            )
        )

    if skip > 0:
        donor_list = donor_list[skip:]
    if limit is not None and limit > 0:
        donor_list = donor_list[:limit]

    return donor_list

@router.get("/responses", response_model=List[DonorResponseModel])
def get_all_responses(
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """Retrieve all donor responses."""
    return db.query(DonorResponse).all()

@router.get("/donations", response_model=List[AdminDonationRecordResponse])
def get_all_donations(
    status: Optional[str] = Query(default=None, description="Filter by status (pending, verified, rejected)"),
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """Retrieve all donation records with enriched donor, request, and verifier details."""
    query = db.query(DonationRecord).order_by(DonationRecord.created_at.desc())
    if status:
        query = query.filter(DonationRecord.status == status)
    donations = query.all()

    responses = []
    for d in donations:
        donor_name = d.donor.full_name if d.donor else None
        donor_email = d.donor.email if d.donor else None
        patient_name = d.blood_request.patient_name if d.blood_request else None
        verifier_name = d.verifier.full_name if d.verifier else None

        responses.append(
            AdminDonationRecordResponse(
                id=d.id,
                donor_id=d.donor_id,
                request_id=d.request_id,
                blood_group=d.blood_group,
                units_donated=d.units_donated,
                donation_date=d.donation_date,
                hospital_name=d.hospital_name,
                notes=d.notes,
                verified_by=d.verified_by,
                status=d.status,
                created_at=d.created_at,
                donor_name=donor_name,
                donor_email=donor_email,
                patient_name=patient_name,
                verifier_name=verifier_name,
            )
        )
    return responses

@router.put("/donations/{donation_id}/verify", response_model=AdminDonationRecordResponse)
def verify_donation(
    donation_id: int,
    verification_in: DonationVerificationCreate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """
    Verify an eligible PENDING donation record with required confirmation reference.
    Idempotent and executed in a single transaction.
    """
    if not verification_in.reference_number or not verification_in.reference_number.strip():
        raise HTTPException(
            status_code=400,
            detail="Verification reference or hospital record ID is required.",
        )

    donation = db.query(DonationRecord).filter(DonationRecord.id == donation_id).first()
    if not donation:
        raise HTTPException(status_code=404, detail="Donation record not found.")

    # Idempotency & Eligibility
    if donation.status == DonationStatus.VERIFIED.value:
        raise HTTPException(status_code=400, detail="Donation record has already been verified.")
    if donation.status != DonationStatus.PENDING.value:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot verify donation with status '{donation.status}'. Only PENDING donations can be verified.",
        )

    ref_clean = verification_in.reference_number.strip()
    actual_date = verification_in.actual_donation_date or donation.donation_date
    if isinstance(actual_date, datetime):
        actual_date = actual_date.date()

    if actual_date and actual_date > date.today():
        raise HTTPException(
            status_code=400,
            detail="FUTURE_DATE_NOT_ALLOWED: Actual donation date cannot be in the future.",
        )

    donor_profile = db.query(DonorProfile).filter(DonorProfile.user_id == donation.donor_id).first()
    if donor_profile and donor_profile.date_of_birth:
        dob = donor_profile.date_of_birth
        if isinstance(dob, datetime):
            dob = dob.date()
        if actual_date and actual_date < dob:
            raise HTTPException(
                status_code=400,
                detail="INVALID_DONATION_DATE: Actual donation date cannot be earlier than donor's date of birth.",
            )

    # Update donation fields
    donation.status = DonationStatus.VERIFIED.value
    donation.verified_by = admin_user.id
    donation.donation_date = actual_date
    if not donation.certificate_id and actual_date:
        from app.routers.donations import generate_certificate_id
        donation.certificate_id = generate_certificate_id(
            donation_id=donation.id,
            donor_id=donation.donor_id,
            donation_date=str(actual_date),
        )
    if verification_in.hospital_name and verification_in.hospital_name.strip():
        donation.hospital_name = verification_in.hospital_name.strip()

    # Verification audit note
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    audit_note = f"[Verified on {now_utc} by Admin #{admin_user.id} ({admin_user.full_name}) | Ref: {ref_clean}]"
    if verification_in.notes and verification_in.notes.strip():
        audit_note += f" Notes: {verification_in.notes.strip()}"

    # Audit if this actual donation occurred within the donor's cooldown window of an earlier verified donation
    if donor_profile and actual_date:
        from app.services.donor_eligibility import COOLDOWN_DAYS_BY_GENDER
        g_val = donor_profile.gender.value if hasattr(donor_profile.gender, "value") else str(donor_profile.gender)
        cd_days = COOLDOWN_DAYS_BY_GENDER.get(g_val)
        if cd_days:
            prior_verified = (
                db.query(DonationRecord)
                .filter(
                    DonationRecord.donor_id == donation.donor_id,
                    DonationRecord.id != donation.id,
                    DonationRecord.status == DonationStatus.VERIFIED.value,
                    DonationRecord.donation_date <= actual_date,
                )
                .order_by(DonationRecord.donation_date.desc())
                .first()
            )
            if prior_verified and prior_verified.donation_date:
                prev_d = prior_verified.donation_date.date() if isinstance(prior_verified.donation_date, datetime) else prior_verified.donation_date
                if (actual_date - prev_d).days < cd_days:
                    audit_note += f" [SAFETY_AUDIT: Verified donation occurred {(actual_date - prev_d).days}d after prior verified donation {prev_d.isoformat()} (< {cd_days}d cooldown)]"

    donation.notes = f"{donation.notes}\n{audit_note}" if donation.notes else audit_note
    db.flush()

    # Synchronize DonorProfile last_donation_date to the latest actual donation date
    sync_donor_last_donation_date(donation.donor_id, db)

    # Send in-app DONATION_VERIFIED notification to donor
    notification = Notification(
        user_id=donation.donor_id,
        type=NotificationType.DONATION_VERIFIED.value,
        title="Donation Verified",
        message=(
            f"Your blood donation of {donation.units_donated} unit(s) ({donation.blood_group}) "
            f"at {donation.hospital_name or 'the hospital'} has been officially verified (Ref: {ref_clean})."
        ),
        link="/donor/donations",
    )
    db.add(notification)

    # Notify owning requester if donation is linked to a blood request
    if donation.blood_request and donation.blood_request.requester_id:
        req_notif = Notification(
            user_id=donation.blood_request.requester_id,
            type=NotificationType.DONATION_VERIFIED.value,
            title="Blood Donation Verified",
            message=(
                f"Great news! The blood donation of {donation.units_donated} unit(s) ({donation.blood_group}) "
                f"for patient {donation.blood_request.patient_name} has been officially verified."
            ),
            link=f"/requester/requests/{donation.blood_request.id}",
        )
        db.add(req_notif)

    db.commit()
    db.refresh(donation)

    return AdminDonationRecordResponse(
        id=donation.id,
        donor_id=donation.donor_id,
        request_id=donation.request_id,
        blood_group=donation.blood_group,
        units_donated=donation.units_donated,
        donation_date=donation.donation_date,
        hospital_name=donation.hospital_name,
        notes=donation.notes,
        verified_by=donation.verified_by,
        status=donation.status,
        created_at=donation.created_at,
        donor_name=donation.donor.full_name if donation.donor else None,
        donor_email=donation.donor.email if donation.donor else None,
        patient_name=donation.blood_request.patient_name if donation.blood_request else None,
        verifier_name=admin_user.full_name,
    )

@router.put("/donations/{donation_id}/reject", response_model=AdminDonationRecordResponse)
def reject_donation(
    donation_id: int,
    rejection_in: DonationRejectionCreate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """Reject an eligible PENDING donation record."""
    if not rejection_in.rejection_reason or not rejection_in.rejection_reason.strip():
        raise HTTPException(status_code=400, detail="Rejection reason is required.")

    donation = db.query(DonationRecord).filter(DonationRecord.id == donation_id).first()
    if not donation:
        raise HTTPException(status_code=404, detail="Donation record not found.")

    if donation.status != DonationStatus.PENDING.value:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot reject donation with status '{donation.status}'. Only PENDING donations can be rejected.",
        )

    reason_clean = rejection_in.rejection_reason.strip()
    donation.status = DonationStatus.REJECTED.value
    donation.verified_by = admin_user.id

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    audit_note = f"[Rejected on {now_utc} by Admin #{admin_user.id} ({admin_user.full_name}) | Reason: {reason_clean}]"
    donation.notes = f"{donation.notes}\n{audit_note}" if donation.notes else audit_note

    # Notify donor of rejection
    notification = Notification(
        user_id=donation.donor_id,
        type=NotificationType.SYSTEM.value,
        title="Donation Verification Rejected",
        message=f"Your donation record #{donation.id} could not be verified. Reason: {reason_clean}",
        link="/donor/donations",
    )
    db.add(notification)

    # Notify owning requester if linked to a blood request
    if donation.blood_request and donation.blood_request.requester_id:
        req_notif = Notification(
            user_id=donation.blood_request.requester_id,
            type=NotificationType.SYSTEM.value,
            title="Donation Verification Rejected",
            message=(
                f"Attention: A blood donation attempt for patient {donation.blood_request.patient_name} "
                f"could not be verified by the admin. Please review your request to coordinate a replacement donor."
            ),
            link=f"/requester/requests/{donation.blood_request.id}",
        )
        db.add(req_notif)

    db.commit()
    db.refresh(donation)

    return AdminDonationRecordResponse(
        id=donation.id,
        donor_id=donation.donor_id,
        request_id=donation.request_id,
        blood_group=donation.blood_group,
        units_donated=donation.units_donated,
        donation_date=donation.donation_date,
        hospital_name=donation.hospital_name,
        notes=donation.notes,
        verified_by=donation.verified_by,
        status=donation.status,
        created_at=donation.created_at,
        donor_name=donation.donor.full_name if donation.donor else None,
        donor_email=donation.donor.email if donation.donor else None,
        patient_name=donation.blood_request.patient_name if donation.blood_request else None,
        verifier_name=admin_user.full_name,
    )

@router.get("/stats")
def get_dashboard_stats(
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Dict[str, Any]:
    """Retrieve comprehensive platform dashboard statistics."""
    total_users = db.query(User).count()
    total_donors = db.query(User).filter(User.role == UserRole.DONOR.value).count()
    active_blood_requests = db.query(BloodRequest).filter(
        BloodRequest.status.in_([RequestStatus.OPEN.value, RequestStatus.IN_PROGRESS.value])
    ).count()
    completed_donations = db.query(DonationRecord).filter(
        DonationRecord.status == DonationStatus.VERIFIED.value
    ).count()

    # Enhanced operational metrics for platform triage
    pending_verifications = db.query(DonationRecord).filter(
        DonationRecord.status == DonationStatus.PENDING.value
    ).count()
    rejected_donations = db.query(DonationRecord).filter(
        DonationRecord.status == DonationStatus.REJECTED.value
    ).count()
    urgent_requests = db.query(BloodRequest).filter(
        BloodRequest.status.in_([RequestStatus.OPEN.value, RequestStatus.IN_PROGRESS.value]),
        BloodRequest.urgency.in_(["urgent", "critical"])
    ).count()
    fulfilled_requests = db.query(BloodRequest).filter(
        BloodRequest.status == RequestStatus.FULFILLED.value
    ).count()
    total_requests = db.query(BloodRequest).count()

    donor_users = db.query(User).filter(User.role == UserRole.DONOR.value).all()
    donors_in_cooldown = 0
    donors_review_required = 0
    for du in donor_users:
        el = evaluate_donor_eligibility(du, db)
        if el.eligibility_status == EligibilityStatus.IN_COOLDOWN.value:
            donors_in_cooldown += 1
        elif el.eligibility_status == EligibilityStatus.REVIEW_REQUIRED.value:
            donors_review_required += 1

    return {
        "total_users": total_users,
        "total_donors": total_donors,
        "active_blood_requests": active_blood_requests,
        "completed_donations": completed_donations,
        "pending_verifications": pending_verifications,
        "rejected_donations": rejected_donations,
        "urgent_requests": urgent_requests,
        "fulfilled_requests": fulfilled_requests,
        "total_requests": total_requests,
        "donors_in_cooldown": donors_in_cooldown,
        "donors_review_required": donors_review_required,
    }


@router.get("/blood-centres")
def list_all_blood_centres(
    status_filter: Optional[str] = Query(None, alias="status"),
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """List all registered blood centres for admin licence verification and oversight."""
    from app.models.blood_centre import BloodCentre
    from app.schemas.blood_centre import BloodCentreResponse

    query = db.query(BloodCentre)
    if status_filter:
        query = query.filter(BloodCentre.status == status_filter)
    rows = query.order_by(BloodCentre.created_at.desc()).all()
    return [BloodCentreResponse.model_validate(c) for c in rows]


@router.put("/blood-centres/{centre_id}/approve")
def approve_blood_centre(
    centre_id: int,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """Verify blood centre licence and approve operational access."""
    from app.models.blood_centre import BloodCentre
    from app.schemas.blood_centre import BloodCentreResponse
    from app.utils.enums import BloodCentreStatus

    centre = db.query(BloodCentre).filter(BloodCentre.id == centre_id).first()
    if not centre:
        raise HTTPException(status_code=404, detail="Blood centre not found.")
    if centre.licence_expiry_date is not None and centre.licence_expiry_date < date.today():
        raise HTTPException(status_code=400, detail="Cannot approve a blood centre with an expired licence.")

    centre.status = BloodCentreStatus.APPROVED.value
    centre.approved_by = admin_user.id
    centre.approved_at = datetime.now(timezone.utc)
    centre.rejection_reason = None
    centre.is_active = True
    if centre.owner_user:
        centre.owner_user.is_verified = True
        centre.owner_user.is_active = True

    db.add(
        Notification(
            user_id=centre.owner_user_id,
            type=NotificationType.CENTRE_APPROVED.value,
            title="Blood Centre Approved",
            message=f"{centre.name} (Licence {centre.licence_number}) has been approved by Admin.",
            link="/blood-centre/dashboard",
        )
    )
    db.add(centre)
    db.commit()
    db.refresh(centre)
    return BloodCentreResponse.model_validate(centre)


@router.put("/blood-centres/{centre_id}/reject")
def reject_blood_centre(
    centre_id: int,
    reason: str = Query(..., min_length=3, max_length=500),
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """Reject a blood centre registration with audit reason."""
    from app.models.blood_centre import BloodCentre
    from app.schemas.blood_centre import BloodCentreResponse
    from app.utils.enums import BloodCentreStatus

    centre = db.query(BloodCentre).filter(BloodCentre.id == centre_id).first()
    if not centre:
        raise HTTPException(status_code=404, detail="Blood centre not found.")

    centre.status = BloodCentreStatus.REJECTED.value
    centre.rejection_reason = reason.strip()
    db.add(
        Notification(
            user_id=centre.owner_user_id,
            type=NotificationType.CENTRE_REJECTED.value,
            title="Blood Centre Registration Rejected",
            message=f"{centre.name} registration was rejected: {reason.strip()}",
            link="/blood-centre/dashboard",
        )
    )
    db.add(centre)
    db.commit()
    db.refresh(centre)
    return BloodCentreResponse.model_validate(centre)


@router.put("/blood-centres/{centre_id}/suspend")
def suspend_blood_centre(
    centre_id: int,
    reason: str = Query(..., min_length=3, max_length=500),
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """Suspend an approved blood centre for oversight/compliance disputes."""
    from app.models.blood_centre import BloodCentre
    from app.schemas.blood_centre import BloodCentreResponse
    from app.utils.enums import BloodCentreStatus

    centre = db.query(BloodCentre).filter(BloodCentre.id == centre_id).first()
    if not centre:
        raise HTTPException(status_code=404, detail="Blood centre not found.")

    centre.status = BloodCentreStatus.SUSPENDED.value
    centre.rejection_reason = reason.strip()
    db.add(centre)
    db.commit()
    db.refresh(centre)
    return BloodCentreResponse.model_validate(centre)


@router.get("/blood-centres/{centre_id}")
def get_blood_centre_detail(
    centre_id: int,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """Get detailed blood centre information including contact person for admin oversight."""
    from app.models.blood_centre import BloodCentre
    from app.schemas.blood_centre import BloodCentreResponse

    centre = db.query(BloodCentre).filter(BloodCentre.id == centre_id).first()
    if not centre:
        raise HTTPException(status_code=404, detail="Blood centre not found.")

    data = BloodCentreResponse.model_validate(centre)
    result = data.model_dump()
    # Enrich with owner/contact person details
    if centre.owner_user:
        result["contact_person"] = centre.owner_user.full_name
        result["owner_email"] = centre.owner_user.email
        result["owner_phone"] = centre.owner_user.phone
    else:
        result["contact_person"] = None
        result["owner_email"] = None
        result["owner_phone"] = None
    return result


@router.get("/blood-centres/{centre_id}/donations")
def get_blood_centre_donations(
    centre_id: int,
    date_from: Optional[date] = Query(None, description="Start date filter (YYYY-MM-DD)"),
    date_to: Optional[date] = Query(None, description="End date filter (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_current_admin_user),
) -> Any:
    """Get donation report and history for a specific blood centre."""
    from app.models.blood_centre import BloodCentre

    centre = db.query(BloodCentre).filter(BloodCentre.id == centre_id).first()
    if not centre:
        raise HTTPException(status_code=404, detail="Blood centre not found.")

    try:
        query = db.query(DonationRecord).filter(DonationRecord.centre_id == centre_id)
        if date_from:
            query = query.filter(DonationRecord.donation_date >= date_from)
        if date_to:
            query = query.filter(DonationRecord.donation_date <= date_to)
        donations = query.order_by(DonationRecord.created_at.desc()).all()
    except Exception:
        db.rollback()
        # Fallback: certificate_id column may not exist yet in some environments
        from sqlalchemy import text as sa_text
        clauses = ["centre_id = :cid"]
        params: Dict[str, Any] = {"cid": centre_id}
        if date_from:
            clauses.append("donation_date >= :d_from")
            params["d_from"] = date_from
        if date_to:
            clauses.append("donation_date <= :d_to")
            params["d_to"] = date_to
        raw = db.execute(
            sa_text(
                "SELECT id, donor_id, blood_group, units_donated, donation_date, "
                "hospital_name, status, centre_id, created_at "
                f"FROM donation_records WHERE {' AND '.join(clauses)} ORDER BY created_at DESC"
            ),
            params,
        ).fetchall()
        # Build lightweight dicts
        donor_ids = {r[1] for r in raw}
        donor_map = {}
        if donor_ids:
            for u in db.query(User).filter(User.id.in_(donor_ids)).all():
                donor_map[u.id] = u.full_name
        history = []
        total_verified = total_pending = total_certificates = 0
        for r in raw:
            st = r[6]
            if st == "verified":
                total_verified += 1
            elif st == "pending":
                total_pending += 1
            history.append({
                "id": r[0], "donor_name": donor_map.get(r[1]),
                "blood_group": r[2], "units_donated": r[3],
                "donation_date": str(r[4]) if r[4] else None,
                "status": st, "certificate_id": None, "hospital_name": r[5],
            })
        return {
            "centre_id": centre_id, "centre_name": centre.name,
            "total_verified": total_verified, "total_pending": total_pending,
            "total_certificates": total_certificates,
            "total_donations": len(history), "donations": history,
        }

    total_verified = sum(1 for d in donations if d.status == "verified")
    total_pending = sum(1 for d in donations if d.status == "pending")
    total_certificates = sum(1 for d in donations if getattr(d, 'certificate_id', None))

    history = []
    for d in donations:
        history.append({
            "id": d.id,
            "donor_name": d.donor.full_name if d.donor else None,
            "blood_group": d.blood_group,
            "units_donated": d.units_donated,
            "donation_date": str(d.donation_date) if d.donation_date else None,
            "status": d.status,
            "certificate_id": getattr(d, 'certificate_id', None),
            "hospital_name": d.hospital_name,
        })

    return {
        "centre_id": centre_id,
        "centre_name": centre.name,
        "total_verified": total_verified,
        "total_pending": total_pending,
        "total_certificates": total_certificates,
        "total_donations": len(donations),
        "donations": history,
    }
