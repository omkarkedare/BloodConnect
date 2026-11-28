"""Centralized Donor Cooldown & Repeat Donation Eligibility Service.

Implements Indian donor selection guidelines for whole blood donation:
- 90-day minimum interval for male donors.
- 120-day minimum interval for female donors.
- First-time donor support when no prior donation history exists.
- Review-required status for unknown donation history or unclear eligibility category (e.g. 'other').
- Strict blocking while actual donation records await verification or active commitments exist.
- Prevention of future dates, date backdating/clearing, and category-swap tampering.
- No cooldown bypass for emergency requests or administrators.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.blood_request import BloodRequest
from app.models.donation_record import DonationRecord
from app.models.donor_profile import DonorProfile
from app.models.donor_response import DonorResponse
from app.models.notification import Notification
from app.models.user import User
from app.services.donor_profile import COMPATIBLE_DONORS, check_donor_profile_completion
from app.utils.enums import (
    BloodGroup,
    DonationHistoryStatus,
    DonationStatus,
    EligibilityStatus,
    Gender,
    NotificationType,
    RequestStatus,
    ResponseStatus,
    UserRole,
)

COOLDOWN_DAYS_MALE = 90
COOLDOWN_DAYS_FEMALE = 120

COOLDOWN_DAYS_BY_GENDER = {
    Gender.MALE.value: COOLDOWN_DAYS_MALE,
    Gender.FEMALE.value: COOLDOWN_DAYS_FEMALE,
}

MEDICAL_FITNESS_DISCLAIMER = (
    "Cooldown completion confirms only that the minimum whole-blood inter-donation interval "
    "(90 days for males, 120 days for females) has passed. Official medical fitness to donate "
    "(hemoglobin, vitals, and clinical screening) is always verified by healthcare staff at the blood bank."
)

COOLDOWN_NOTIFICATION_TITLE = "Donation Cooldown Completed"


def _to_date(value: Optional[object]) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _strip_tz(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=None) if dt.tzinfo is not None else dt


@dataclass
class DonorEligibilityResult:
    eligibility_status: str
    is_eligible: bool
    can_respond: bool
    is_available: bool
    is_profile_complete: bool
    is_first_time_donor: bool = False
    requires_history_confirmation: bool = False
    has_verified_history: bool = False
    verified_donation_date: Optional[date] = None
    cooldown_completed: bool = False
    in_cooldown: bool = False
    pending_verification: bool = False
    active_commitment: bool = False
    review_required: bool = False
    gender: Optional[str] = None
    cooldown_days: Optional[int] = None
    days_elapsed: Optional[int] = None
    days_remaining: int = 0
    progress_percentage: int = 0
    latest_donation_date: Optional[date] = None
    latest_donation_source: Optional[str] = None
    next_eligible_date: Optional[date] = None
    donation_history_status: Optional[str] = None
    rule_applied: Optional[str] = None
    block_code: Optional[str] = None
    reasons: List[str] = field(default_factory=list)
    medical_fitness_disclaimer: str = MEDICAL_FITNESS_DISCLAIMER
    profile: Optional[DonorProfile] = None


def get_latest_verified_donation_date(
    donor_id: int,
    db: Session,
    *,
    as_of_date: Optional[date] = None,
) -> Optional[date]:
    """Return the latest valid donation_date from verified DonationRecords (<= as_of_date)."""
    today = as_of_date or date.today()
    verified_records = (
        db.query(DonationRecord)
        .filter(
            DonationRecord.donor_id == donor_id,
            DonationRecord.status == DonationStatus.VERIFIED.value,
        )
        .all()
    )
    valid_dates = []
    for rec in verified_records:
        d = _to_date(rec.donation_date)
        if d is not None and d <= today:
            valid_dates.append(d)
    return max(valid_dates) if valid_dates else None


def reconcile_verified_history_to_profile(
    donor_id: int,
    profile: Optional[DonorProfile],
    db: Session,
    *,
    as_of_date: Optional[date] = None,
) -> bool:
    """
    Ensure DonorProfile automatically reflects authoritative verified DonationRecords
    without manual donor intervention. Returns True if profile fields were updated.
    """
    if profile is None:
        return False
    latest_verified = get_latest_verified_donation_date(donor_id, db, as_of_date=as_of_date)
    if latest_verified is None:
        return False

    changed = False
    current_date = _to_date(profile.last_donation_date)
    if current_date is None or latest_verified > current_date:
        profile.last_donation_date = latest_verified
        if (
            profile.cooldown_notified_for_date is not None
            and latest_verified > profile.cooldown_notified_for_date
        ):
            profile.cooldown_notified_for_date = None
        changed = True

    if profile.donation_history_status != DonationHistoryStatus.KNOWN_DATE.value:
        profile.donation_history_status = DonationHistoryStatus.KNOWN_DATE.value
        changed = True

    if changed:
        db.add(profile)
    return changed


def get_latest_actual_donation_date(
    donor_id: int,
    profile: Optional[DonorProfile],
    db: Session,
    *,
    as_of_date: Optional[date] = None,
) -> Tuple[Optional[date], Optional[str], Optional[date]]:
    """
    Determine the latest actual donation date from BOTH verified DonationRecord rows
    and self-reported DonorProfile.last_donation_date.

    Rejected records are ignored. Pending records are handled separately as verification blockers.
    Returns (latest_valid_date, source, future_invalid_date).
    """
    today = as_of_date or date.today()

    verified_records = (
        db.query(DonationRecord)
        .filter(
            DonationRecord.donor_id == donor_id,
            DonationRecord.status == DonationStatus.VERIFIED.value,
        )
        .all()
    )

    verified_dates: List[date] = []
    future_dates: List[date] = []

    for rec in verified_records:
        rec_date = _to_date(rec.donation_date)
        if rec_date is None:
            continue
        if rec_date > today:
            future_dates.append(rec_date)
        else:
            verified_dates.append(rec_date)

    latest_verified = max(verified_dates) if verified_dates else None

    self_reported = _to_date(profile.last_donation_date) if profile else None
    if self_reported is not None and self_reported > today:
        future_dates.append(self_reported)
        self_reported_valid = None
    else:
        self_reported_valid = self_reported

    if future_dates:
        return None, None, max(future_dates)

    if latest_verified is not None and self_reported_valid is not None:
        if latest_verified >= self_reported_valid:
            return latest_verified, "verified_record", None
        return self_reported_valid, "self_reported", None

    if latest_verified is not None:
        return latest_verified, "verified_record", None

    if self_reported_valid is not None:
        return self_reported_valid, "self_reported", None

    return None, None, None


def get_donor_recorded_floor_date(
    donor_id: int,
    profile: Optional[DonorProfile],
    db: Session,
) -> Optional[date]:
    """
    Return the most recent recorded donation date (verified or existing profile self-reported),
    used as a lower bound to prevent backdating or clearing donation dates.
    """
    dates: List[date] = []
    verified_records = (
        db.query(DonationRecord)
        .filter(
            DonationRecord.donor_id == donor_id,
            DonationRecord.status == DonationStatus.VERIFIED.value,
        )
        .all()
    )
    for rec in verified_records:
        d = _to_date(rec.donation_date)
        if d is not None:
            dates.append(d)

    if profile and profile.last_donation_date is not None:
        d = _to_date(profile.last_donation_date)
        if d is not None:
            dates.append(d)

    return max(dates) if dates else None


def has_donor_recorded_history_or_commitments(
    donor_id: int,
    profile: Optional[DonorProfile],
    db: Session,
) -> bool:
    """Return True if the donor has any recorded donation date, non-rejected donation, or active response."""
    if profile and profile.last_donation_date is not None:
        return True

    non_rejected_donation = (
        db.query(DonationRecord)
        .filter(
            DonationRecord.donor_id == donor_id,
            DonationRecord.status.in_([DonationStatus.PENDING.value, DonationStatus.VERIFIED.value]),
        )
        .first()
    )
    if non_rejected_donation is not None:
        return True

    active_resp = (
        db.query(DonorResponse)
        .filter(
            DonorResponse.donor_id == donor_id,
            DonorResponse.status.in_([ResponseStatus.PENDING.value, ResponseStatus.ACCEPTED.value]),
        )
        .first()
    )
    return active_resp is not None


def _find_pending_donations(donor_id: int, db: Session) -> List[DonationRecord]:
    return (
        db.query(DonationRecord)
        .filter(
            DonationRecord.donor_id == donor_id,
            DonationRecord.status == DonationStatus.PENDING.value,
        )
        .all()
    )


def lock_donor_for_eligibility_update(
    donor_id: int,
    db: Session,
    *,
    request_id: Optional[int] = None,
) -> None:
    """
    Acquire row-level database locks (SELECT ... FOR UPDATE on InnoDB/MySQL; no-op on SQLite)
    in canonical order to serialize concurrent responses and requester acceptances for a donor.

    On MySQL REPEATABLE READ, ends any prior read-only snapshot transaction before acquiring the
    first lock so the subsequent consistent-read snapshot reflects all recently committed rows.
    """
    if db.bind is not None and db.bind.dialect.name == "mysql":
        if not db.new and not db.dirty and not db.deleted:
            db.commit()
    db.query(User).filter(User.id == donor_id).with_for_update().first()
    db.query(DonorProfile).filter(DonorProfile.user_id == donor_id).with_for_update().first()
    if request_id is not None:
        db.query(BloodRequest).filter(BloodRequest.id == request_id).with_for_update().first()
    db.query(DonorResponse).filter(DonorResponse.donor_id == donor_id).with_for_update().all()
    db.query(DonationRecord).filter(DonationRecord.donor_id == donor_id).with_for_update().all()


def _find_active_commitments(
    donor_id: int,
    db: Session,
    *,
    now_utc: datetime,
    exclude_response_id: Optional[int] = None,
    allow_request_id: Optional[int] = None,
    include_pending: bool = True,
) -> List[DonorResponse]:
    """
    Find pending or accepted DonorResponse records representing active commitments.
    Excludes expired/cancelled requests and accepted responses whose donation was verified or rejected.
    When include_pending=False (used during requester acceptance), only ACCEPTED commitments block
    so legacy unaccepted pending responses never deadlock each other.
    """
    statuses = (
        [ResponseStatus.PENDING.value, ResponseStatus.ACCEPTED.value]
        if include_pending
        else [ResponseStatus.ACCEPTED.value]
    )
    query = (
        db.query(DonorResponse)
        .join(BloodRequest, DonorResponse.request_id == BloodRequest.id)
        .filter(
            DonorResponse.donor_id == donor_id,
            DonorResponse.status.in_(statuses),
        )
    )
    if exclude_response_id is not None:
        query = query.filter(DonorResponse.id != exclude_response_id)
    if allow_request_id is not None:
        query = query.filter(DonorResponse.request_id != allow_request_id)

    candidates = query.all()
    if not candidates:
        return []

    # Load donation records for this donor to ignore accepted commitments that already concluded
    donor_donations = (
        db.query(DonationRecord)
        .filter(
            DonationRecord.donor_id == donor_id,
            DonationRecord.request_id.isnot(None),
        )
        .all()
    )
    concluded_request_ids = {
        rec.request_id
        for rec in donor_donations
        if (rec.status.value if hasattr(rec.status, "value") else rec.status)
        in (DonationStatus.VERIFIED.value, DonationStatus.REJECTED.value)
    }

    latest_verified_date = get_latest_verified_donation_date(donor_id, db)

    active: List[DonorResponse] = []
    for resp in candidates:
        req = resp.blood_request
        if not req:
            continue
        req_status = req.status.value if hasattr(req.status, "value") else str(req.status)
        if req_status in (RequestStatus.CANCELLED.value, RequestStatus.EXPIRED.value):
            continue

        resp_status = resp.status.value if hasattr(resp.status, "value") else str(resp.status)
        exp = _strip_tz(req.expires_at)

        if resp_status == ResponseStatus.PENDING.value:
            # Unaccepted pending offers on FULFILLED requests are no longer actionable
            if req_status in (RequestStatus.OPEN.value, RequestStatus.IN_PROGRESS.value):
                if exp is None or exp > now_utc:
                    # Legacy unaccepted pending offers created on/before a later verified donation are resolved
                    resp_date = resp.responded_at.date() if getattr(resp, "responded_at", None) else None
                    if latest_verified_date is not None and resp_date is not None and resp_date <= latest_verified_date:
                        continue
                    active.append(resp)
        elif resp_status == ResponseStatus.ACCEPTED.value:
            # Preserve accepted commitments on FULFILLED requests unless this donor's donation was concluded
            if req.id not in concluded_request_ids:
                active.append(resp)

    return active


def evaluate_donor_eligibility(
    user: User,
    db: Session,
    *,
    as_of_date: Optional[date] = None,
    exclude_response_id: Optional[int] = None,
    allow_request_id: Optional[int] = None,
    require_city: bool = True,
    include_pending_commitments: bool = True,
) -> DonorEligibilityResult:
    """
    Centralized eligibility evaluation combining profile completion, verification locks,
    active commitments, review-required categories/histories, and Indian whole-blood cooldowns.
    """
    today = as_of_date or date.today()
    now_utc = datetime.utcnow()

    profile_status = check_donor_profile_completion(user, db)
    profile = profile_status.profile

    effective_missing = list(profile_status.missing_fields)
    if not require_city and "city" in effective_missing:
        effective_missing.remove("city")

    profile_complete_for_check = bool(
        profile_status.is_active
        and profile is not None
        and not effective_missing
        and not profile_status.validation_errors
    )

    if not profile_complete_for_check or profile is None:
        return DonorEligibilityResult(
            eligibility_status=EligibilityStatus.INCOMPLETE_PROFILE.value,
            is_eligible=False,
            can_respond=False,
            is_available=profile_status.is_available,
            is_profile_complete=False,
            gender=(
                profile.gender.value
                if profile and hasattr(profile.gender, "value")
                else (profile.gender if profile else None)
            ),
            donation_history_status=(
                getattr(profile, "donation_history_status", None) if profile else None
            ),
            block_code="DONOR_PROFILE_INCOMPLETE",
            reasons=list(profile_status.reasons),
            profile=profile,
        )

    gender_val = profile.gender.value if hasattr(profile.gender, "value") else str(profile.gender)
    cooldown_days = COOLDOWN_DAYS_BY_GENDER.get(gender_val)
    if gender_val == Gender.MALE.value:
        rule_applied = "Indian Donor Selection Guidelines — Whole Blood (90-day male cooldown)"
    elif gender_val == Gender.FEMALE.value:
        rule_applied = "Indian Donor Selection Guidelines — Whole Blood (120-day female cooldown)"
    else:
        rule_applied = "Unclear eligibility category — Medical/Admin review required"

    latest_verified_date = get_latest_verified_donation_date(user.id, db, as_of_date=today)
    has_verified_history = latest_verified_date is not None

    latest_date, latest_source, future_invalid = get_latest_actual_donation_date(
        user.id, profile, db, as_of_date=today
    )

    if has_verified_history or latest_date is not None:
        history_status = DonationHistoryStatus.KNOWN_DATE.value
    else:
        history_status = (
            getattr(profile, "donation_history_status", None)
            or DonationHistoryStatus.UNCONFIRMED.value
        )

    requires_confirmation = bool(
        not has_verified_history
        and latest_date is None
        and history_status == DonationHistoryStatus.UNCONFIRMED.value
    )

    # Compute baseline cooldown metrics whenever latest_date and cooldown_days are known
    days_elapsed: Optional[int] = None
    days_remaining = 0
    progress_percentage = 0
    next_eligible_date: Optional[date] = None
    in_cooldown_window = False
    cooldown_completed = False

    if latest_date is not None and cooldown_days is not None:
        days_elapsed = (today - latest_date).days
        next_eligible_date = latest_date + timedelta(days=cooldown_days)
        if days_elapsed < cooldown_days:
            in_cooldown_window = True
            days_remaining = cooldown_days - days_elapsed
            progress_percentage = max(0, min(99, int((days_elapsed / cooldown_days) * 100)))
        else:
            days_remaining = 0
            progress_percentage = 100
            cooldown_completed = True

    pending_donations = _find_pending_donations(user.id, db)
    active_commitments = _find_active_commitments(
        user.id,
        db,
        now_utc=now_utc,
        exclude_response_id=exclude_response_id,
        allow_request_id=allow_request_id,
        include_pending=include_pending_commitments,
    )

    # Collect all independent blocking reasons so multi-blocker states are transparent
    blocking_reasons: List[str] = []
    if pending_donations:
        blocking_reasons.append(
            "You have an actual donation record awaiting admin verification. Repeat donations are blocked until verification is completed."
        )
    if active_commitments:
        blocking_reasons.append(
            "You already have an active donation commitment on another blood request. Complete or withdraw it before responding elsewhere."
        )
    if cooldown_days is None:
        blocking_reasons.append(
            "Eligibility category ('other') is outside standard 90-day male / 120-day female guidelines and requires medical/admin review."
        )
    elif requires_confirmation:
        blocking_reasons.append(
            "One-time donation history confirmation is required because no prior verified BloodConnect records or donation date are on file."
        )
    elif history_status == DonationHistoryStatus.UNKNOWN.value or (
        history_status == DonationHistoryStatus.KNOWN_DATE.value and latest_date is None
    ):
        blocking_reasons.append(
            "Prior donation date is unknown or missing. Please provide your last donation date or complete medical/admin review before donating."
        )
    if in_cooldown_window and latest_date is not None and next_eligible_date is not None:
        blocking_reasons.append(
            f"Whole blood cooldown active ({cooldown_days}-day {gender_val} rule). "
            f"{days_remaining} day(s) remaining; next eligible on {next_eligible_date.isoformat()}."
        )
    if not profile.is_available:
        blocking_reasons.append(
            "You are currently marked as unavailable for blood donation. Enable availability in your profile before responding."
        )

    review_needed = bool(
        cooldown_days is None
        or requires_confirmation
        or history_status == DonationHistoryStatus.UNKNOWN.value
        or (history_status == DonationHistoryStatus.KNOWN_DATE.value and latest_date is None)
    )

    common_kwargs = dict(
        is_available=bool(profile.is_available),
        is_profile_complete=True,
        is_first_time_donor=bool(latest_date is None and history_status == DonationHistoryStatus.FIRST_TIME.value),
        requires_history_confirmation=requires_confirmation,
        has_verified_history=has_verified_history,
        verified_donation_date=latest_verified_date,
        in_cooldown=in_cooldown_window,
        cooldown_completed=cooldown_completed,
        pending_verification=bool(pending_donations),
        active_commitment=bool(active_commitments),
        review_required=review_needed,
        gender=gender_val,
        cooldown_days=cooldown_days,
        days_elapsed=days_elapsed,
        days_remaining=days_remaining,
        progress_percentage=progress_percentage,
        latest_donation_date=latest_date,
        latest_donation_source=latest_source,
        next_eligible_date=next_eligible_date,
        donation_history_status=history_status,
        rule_applied=rule_applied,
        reasons=blocking_reasons,
        profile=profile,
    )

    # 1. Future / corrupt donation date -> Review Required
    if future_invalid is not None:
        return DonorEligibilityResult(
            eligibility_status=EligibilityStatus.REVIEW_REQUIRED.value,
            is_eligible=False,
            can_respond=False,
            is_available=bool(profile.is_available),
            is_profile_complete=True,
            has_verified_history=has_verified_history,
            verified_donation_date=latest_verified_date,
            review_required=True,
            gender=gender_val,
            cooldown_days=cooldown_days,
            donation_history_status=history_status,
            rule_applied=rule_applied,
            block_code="REVIEW_REQUIRED",
            reasons=[
                f"Recorded donation date ({future_invalid.isoformat()}) is in the future and requires administrative review."
            ],
            profile=profile,
        )

    # 2. Pending verification -> Block repeat donations until verified or rejected
    if pending_donations:
        return DonorEligibilityResult(
            eligibility_status=EligibilityStatus.PENDING_VERIFICATION.value,
            is_eligible=False,
            can_respond=False,
            block_code="DONATION_VERIFICATION_PENDING",
            **common_kwargs,
        )

    # 3. Active concurrent commitment (pending or accepted response on an active request)
    if active_commitments:
        return DonorEligibilityResult(
            eligibility_status=EligibilityStatus.ACTIVE_COMMITMENT.value,
            is_eligible=False,
            can_respond=False,
            block_code="ACTIVE_DONATION_COMMITMENT",
            **common_kwargs,
        )

    # 4. Unclear eligibility category (gender='other'), unconfirmed NULL history, or unknown history
    if cooldown_days is None:
        return DonorEligibilityResult(
            eligibility_status=EligibilityStatus.REVIEW_REQUIRED.value,
            is_eligible=False,
            can_respond=False,
            block_code="REVIEW_REQUIRED",
            **common_kwargs,
        )

    if requires_confirmation:
        return DonorEligibilityResult(
            eligibility_status=EligibilityStatus.REVIEW_REQUIRED.value,
            is_eligible=False,
            can_respond=False,
            block_code="HISTORY_CONFIRMATION_REQUIRED",
            **common_kwargs,
        )

    if history_status == DonationHistoryStatus.UNKNOWN.value or (
        history_status == DonationHistoryStatus.KNOWN_DATE.value and latest_date is None
    ):
        return DonorEligibilityResult(
            eligibility_status=EligibilityStatus.REVIEW_REQUIRED.value,
            is_eligible=False,
            can_respond=False,
            block_code="REVIEW_REQUIRED",
            **common_kwargs,
        )

    # 5. Active Cooldown Window
    if in_cooldown_window and latest_date is not None and next_eligible_date is not None:
        return DonorEligibilityResult(
            eligibility_status=EligibilityStatus.IN_COOLDOWN.value,
            is_eligible=False,
            can_respond=False,
            block_code="DONATION_COOLDOWN_ACTIVE",
            **common_kwargs,
        )

    # 6. Explicitly confirmed First-Time donor (no prior donation date, clear category, no blockers)
    if latest_date is None and history_status == DonationHistoryStatus.FIRST_TIME.value:
        reasons = [
            "First-time donor with complete profile and clear eligibility category. Cooldown interval satisfied."
        ]
        if not profile.is_available:
            reasons.append(
                "You are currently marked as unavailable for blood donation. Enable availability in your profile before responding."
            )
        return DonorEligibilityResult(
            eligibility_status=EligibilityStatus.ELIGIBLE.value,
            is_eligible=True,
            can_respond=bool(profile.is_available),
            is_available=bool(profile.is_available),
            is_profile_complete=True,
            is_first_time_donor=True,
            has_verified_history=False,
            verified_donation_date=None,
            cooldown_completed=True,
            gender=gender_val,
            cooldown_days=cooldown_days,
            days_elapsed=None,
            days_remaining=0,
            progress_percentage=100,
            latest_donation_date=None,
            latest_donation_source=None,
            next_eligible_date=None,
            donation_history_status=history_status,
            rule_applied=rule_applied,
            block_code=None if profile.is_available else "DONOR_UNAVAILABLE",
            reasons=reasons,
            profile=profile,
        )

    # 7. Repeat donor with completed cooldown
    reasons = [
        f"Whole blood cooldown completed ({days_elapsed} days elapsed since {latest_date.isoformat()} under {cooldown_days}-day {gender_val} rule)."
    ]
    if not profile.is_available:
        reasons.append(
            "You are currently marked as unavailable for blood donation. Enable availability in your profile before responding."
        )
    return DonorEligibilityResult(
        eligibility_status=EligibilityStatus.ELIGIBLE.value,
        is_eligible=True,
        can_respond=bool(profile.is_available),
        is_available=bool(profile.is_available),
        is_profile_complete=True,
        is_first_time_donor=False,
        has_verified_history=has_verified_history,
        verified_donation_date=latest_verified_date,
        cooldown_completed=True,
        gender=gender_val,
        cooldown_days=cooldown_days,
        days_elapsed=days_elapsed,
        days_remaining=0,
        progress_percentage=100,
        latest_donation_date=latest_date,
        latest_donation_source=latest_source,
        next_eligible_date=next_eligible_date,
        donation_history_status=history_status,
        rule_applied=rule_applied,
        block_code=None if profile.is_available else "DONOR_UNAVAILABLE",
        reasons=reasons,
        profile=profile,
    )


def validate_donor_eligibility_for_response(
    donor: User,
    blood_request: BloodRequest,
    db: Session,
    *,
    exclude_response_id: Optional[int] = None,
    include_pending_commitments: bool = True,
) -> DonorEligibilityResult:
    """
    Enforce complete donor readiness, cooldown, verification lock, commitment lock,
    availability, and ABO/Rh compatibility before creating or accepting a response.
    Never bypassed for emergency requests or administrators.
    """
    eligibility = evaluate_donor_eligibility(
        donor,
        db,
        exclude_response_id=exclude_response_id,
        include_pending_commitments=include_pending_commitments,
    )

    if not eligibility.is_profile_complete:
        detail = eligibility.reasons[0] if eligibility.reasons else "Donor profile is incomplete."
        raise HTTPException(
            status_code=400,
            detail=f"DONOR_PROFILE_INCOMPLETE: {detail}",
        )

    if eligibility.pending_verification:
        raise HTTPException(
            status_code=400,
            detail=f"DONATION_VERIFICATION_PENDING: {eligibility.reasons[0]}",
        )

    if eligibility.active_commitment:
        raise HTTPException(
            status_code=400,
            detail=f"ACTIVE_DONATION_COMMITMENT: {eligibility.reasons[0]}",
        )

    if eligibility.review_required:
        code = eligibility.block_code or "REVIEW_REQUIRED"
        raise HTTPException(
            status_code=400,
            detail=f"{code}: {eligibility.reasons[0]}",
        )

    if eligibility.in_cooldown:
        raise HTTPException(
            status_code=400,
            detail=f"DONATION_COOLDOWN_ACTIVE: {eligibility.reasons[0]}",
        )

    if not eligibility.is_available:
        raise HTTPException(
            status_code=400,
            detail=(
                "DONOR_UNAVAILABLE: You are currently marked as unavailable for blood donation. "
                "Please enable availability in your profile before responding."
            ),
        )

    # ABO/Rh medical compatibility check
    try:
        recipient_bg = BloodGroup(blood_request.blood_group)
        compatible_donor_groups = COMPATIBLE_DONORS.get(recipient_bg, [recipient_bg])
        donor_bg = BloodGroup(eligibility.profile.blood_group)
    except (ValueError, KeyError, AttributeError):
        raise HTTPException(
            status_code=400,
            detail="BLOOD_GROUP_INCOMPATIBLE: Invalid blood group encountered during compatibility check.",
        )

    if donor_bg not in compatible_donor_groups:
        raise HTTPException(
            status_code=400,
            detail=(
                f"BLOOD_GROUP_INCOMPATIBLE: Donor blood group {donor_bg.value} is not medically "
                f"compatible with recipient blood group {recipient_bg.value}."
            ),
        )

    return eligibility


def apply_donor_history_update(
    profile: DonorProfile,
    donor_id: int,
    db: Session,
    *,
    has_last_date_field: bool,
    new_last_date: Optional[date],
    new_history_status: Optional[str],
    effective_dob: Optional[date],
) -> None:
    """
    Centralized anti-tampering validator & applier for donor history confirmation and external
    donation date updates. Prevents clearing, backdating, or overwriting verified donation history.
    """
    today = date.today()
    reconcile_verified_history_to_profile(donor_id, profile, db, as_of_date=today)
    floor_date = get_donor_recorded_floor_date(donor_id, profile, db)

    if has_last_date_field:
        if new_last_date is not None:
            if new_last_date > today:
                raise HTTPException(
                    status_code=400,
                    detail="FUTURE_DATE_NOT_ALLOWED: Last donation date cannot be in the future.",
                )
            if effective_dob and new_last_date < effective_dob:
                raise HTTPException(
                    status_code=400,
                    detail="INVALID_DONATION_DATE: Last donation date cannot be earlier than date of birth.",
                )
            if floor_date is not None and new_last_date < floor_date:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"DATE_MANIPULATION_BLOCKED: Cannot backdate last donation date earlier than "
                        f"recorded/verified donation date ({floor_date.isoformat()}). Contact an administrator for corrections."
                    ),
                )
            profile.last_donation_date = new_last_date
            profile.donation_history_status = DonationHistoryStatus.KNOWN_DATE.value
            if (
                profile.cooldown_notified_for_date is not None
                and new_last_date > profile.cooldown_notified_for_date
            ):
                profile.cooldown_notified_for_date = None
        else:
            if floor_date is not None:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"DATE_MANIPULATION_BLOCKED: Cannot clear an existing or verified donation date "
                        f"({floor_date.isoformat()}). Contact an administrator for corrections."
                    ),
                )
            profile.last_donation_date = None

    effective_last_date = profile.last_donation_date
    if new_history_status is not None:
        if new_history_status in (
            DonationHistoryStatus.FIRST_TIME.value,
            DonationHistoryStatus.UNCONFIRMED.value,
        ) and (effective_last_date is not None or floor_date is not None):
            raise HTTPException(
                status_code=400,
                detail="DATE_MANIPULATION_BLOCKED: Cannot switch to first-time or unconfirmed status when a donation date is recorded.",
            )
        if new_history_status == DonationHistoryStatus.UNKNOWN.value and floor_date is not None:
            raise HTTPException(
                status_code=400,
                detail="DATE_MANIPULATION_BLOCKED: Cannot mark donation history as unknown when a donation date is recorded.",
            )
        if effective_last_date is not None:
            profile.donation_history_status = DonationHistoryStatus.KNOWN_DATE.value
        else:
            profile.donation_history_status = new_history_status
    elif effective_last_date is not None:
        profile.donation_history_status = DonationHistoryStatus.KNOWN_DATE.value


def sync_donor_last_donation_date(donor_id: int, db: Session) -> Optional[date]:
    """
    Synchronize DonorProfile.last_donation_date and donation_history_status after admin verification
    or profile creation using the latest valid actual donation date across verified records and existing profile date.
    """
    profile = db.query(DonorProfile).filter(DonorProfile.user_id == donor_id).first()
    if not profile:
        return None

    reconcile_verified_history_to_profile(donor_id, profile, db)
    latest_date, _, _ = get_latest_actual_donation_date(donor_id, profile, db)
    if latest_date is not None:
        profile.last_donation_date = latest_date
        profile.donation_history_status = DonationHistoryStatus.KNOWN_DATE.value
        if profile.cooldown_notified_for_date != latest_date:
            if (
                profile.cooldown_notified_for_date is None
                or latest_date > profile.cooldown_notified_for_date
            ):
                profile.cooldown_notified_for_date = None
        db.add(profile)
    return latest_date


def sync_cooldown_completion_notification(
    user: User,
    eligibility: DonorEligibilityResult,
    db: Session,
) -> Optional[Notification]:
    """
    Create a single non-duplicate in-app notification when a donor's post-donation cooldown
    period completes. Never fires for first-time donors, in-cooldown, pending, or review-required donors.
    """
    role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
    if role_val != UserRole.DONOR.value:
        return None

    profile = eligibility.profile
    if (
        profile is None
        or eligibility.eligibility_status != EligibilityStatus.ELIGIBLE.value
        or eligibility.latest_donation_date is None
        or not eligibility.cooldown_completed
        or eligibility.is_first_time_donor
    ):
        return None

    cycle_date = eligibility.latest_donation_date
    if profile.cooldown_notified_for_date == cycle_date:
        return None

    # Atomic compare-and-set on DonorProfile prevents duplicate notifications when
    # /donors/readiness, /donors/eligibility, and /notifications/ are polled in parallel.
    updated_rows = (
        db.query(DonorProfile)
        .filter(
            DonorProfile.id == profile.id,
            (DonorProfile.cooldown_notified_for_date.is_(None))
            | (DonorProfile.cooldown_notified_for_date != cycle_date),
        )
        .update(
            {DonorProfile.cooldown_notified_for_date: cycle_date},
            synchronize_session=False,
        )
    )
    if updated_rows == 0:
        db.rollback()
        db.refresh(profile)
        return None

    cycle_iso = cycle_date.isoformat()
    existing = (
        db.query(Notification)
        .filter(
            Notification.user_id == user.id,
            Notification.title == COOLDOWN_NOTIFICATION_TITLE,
            Notification.message.contains(cycle_iso),
        )
        .first()
    )
    if existing:
        db.commit()
        db.refresh(profile)
        return None

    notif = Notification(
        user_id=user.id,
        type=NotificationType.SYSTEM.value,
        title=COOLDOWN_NOTIFICATION_TITLE,
        message=(
            f"Your {eligibility.cooldown_days}-day whole blood donation cooldown period "
            f"(from donation on {cycle_iso}) is complete. Note: Cooldown completion does not "
            "substitute for official medical fitness screening at the blood bank."
        ),
        link="/donor/dashboard",
    )
    db.add(notif)
    db.commit()
    db.refresh(profile)
    db.refresh(notif)
    return notif
