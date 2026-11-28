from datetime import date, datetime
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_active_user, get_current_donor_user, get_current_requester_user
from app.database.database import get_db
from app.models.user import User
from app.models.donor_profile import DonorProfile
from app.schemas.donor import (
    DonorProfileCreate,
    DonorProfileUpdate,
    DonorProfileResponse,
    DonorHistoryConfirmRequest,
    ExternalDonationReportRequest,
    DonorEligibilityResponse,
    DonorReadinessResponse,
    DonorAchievementsResponse,
)
from app.services.donor_profile import check_donor_profile_completion
from app.services.donor_eligibility import (
    apply_donor_history_update,
    evaluate_donor_eligibility,
    get_latest_verified_donation_date,
    has_donor_recorded_history_or_commitments,
    reconcile_verified_history_to_profile,
    sync_cooldown_completion_notification,
    sync_donor_last_donation_date,
)
from app.services.achievements import calculate_donor_achievements
from app.utils.enums import BloodGroup, DonationHistoryStatus

router = APIRouter()


def _to_eligibility_schema(res) -> DonorEligibilityResponse:
    return DonorEligibilityResponse(
        eligibility_status=res.eligibility_status,
        is_eligible=res.is_eligible,
        can_respond=res.can_respond,
        is_available=res.is_available,
        is_profile_complete=res.is_profile_complete,
        is_first_time_donor=res.is_first_time_donor,
        requires_history_confirmation=res.requires_history_confirmation,
        has_verified_history=res.has_verified_history,
        verified_donation_date=res.verified_donation_date,
        cooldown_completed=res.cooldown_completed,
        in_cooldown=res.in_cooldown,
        pending_verification=res.pending_verification,
        active_commitment=res.active_commitment,
        review_required=res.review_required,
        gender=res.gender,
        cooldown_days=res.cooldown_days,
        days_elapsed=res.days_elapsed,
        days_remaining=res.days_remaining,
        progress_percentage=res.progress_percentage,
        latest_donation_date=res.latest_donation_date,
        latest_donation_source=res.latest_donation_source,
        next_eligible_date=res.next_eligible_date,
        donation_history_status=res.donation_history_status,
        rule_applied=res.rule_applied,
        block_code=res.block_code,
        reasons=res.reasons,
        medical_fitness_disclaimer=res.medical_fitness_disclaimer,
    )


@router.post("/", response_model=DonorProfileResponse)
def create_donor_profile(
    *,
    db: Session = Depends(get_db),
    profile_in: DonorProfileCreate,
    current_user: User = Depends(get_current_donor_user),
) -> Any:
    """Create a donor profile for the current user."""
    profile = db.query(DonorProfile).filter(DonorProfile.user_id == current_user.id).first()
    if profile:
        raise HTTPException(status_code=400, detail="Donor profile already exists.")

    if profile_in.weight_kg is not None and profile_in.weight_kg < 45:
        raise HTTPException(status_code=400, detail="Weight must be at least 45kg to donate.")

    today = date.today()
    dob = profile_in.date_of_birth
    if dob:
        if isinstance(dob, datetime):
            dob = dob.date()
        age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        if age < 18:
            raise HTTPException(status_code=400, detail="Donor must be at least 18 years old to donate.")

    verified_floor = get_latest_verified_donation_date(current_user.id, db, as_of_date=today)
    last_date = profile_in.last_donation_date
    if last_date is not None:
        if last_date > today:
            raise HTTPException(
                status_code=400,
                detail="FUTURE_DATE_NOT_ALLOWED: Last donation date cannot be in the future.",
            )
        if dob and last_date < dob:
            raise HTTPException(
                status_code=400,
                detail="INVALID_DONATION_DATE: Last donation date cannot be earlier than date of birth.",
            )
        if verified_floor is not None and last_date < verified_floor:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"DATE_MANIPULATION_BLOCKED: Verified BloodConnect donation on {verified_floor.isoformat()} "
                    "cannot be overwritten with an earlier date."
                ),
            )

    req_history = (
        profile_in.donation_history_status.value
        if profile_in.donation_history_status is not None
        else None
    )
    if req_history == DonationHistoryStatus.FIRST_TIME.value and (
        last_date is not None or verified_floor is not None
    ):
        raise HTTPException(
            status_code=400,
            detail="DATE_MANIPULATION_BLOCKED: Cannot mark as first-time donor when a donation record or date exists.",
        )

    if last_date is not None or verified_floor is not None:
        history_status = DonationHistoryStatus.KNOWN_DATE.value
        effective_last_date = max(d for d in (last_date, verified_floor) if d is not None)
    elif req_history is not None:
        history_status = req_history
        effective_last_date = None
    else:
        # Never classify NULL donation dates as first-time without explicit confirmation
        history_status = DonationHistoryStatus.UNCONFIRMED.value
        effective_last_date = None

    db_profile = DonorProfile(
        user_id=current_user.id,
        blood_group=profile_in.blood_group.value,
        date_of_birth=profile_in.date_of_birth,
        gender=profile_in.gender.value,
        weight_kg=profile_in.weight_kg,
        address=profile_in.address,
        city=profile_in.city,
        state=profile_in.state,
        is_available=profile_in.is_available,
        last_donation_date=effective_last_date,
        donation_history_status=history_status,
        medical_conditions=profile_in.medical_conditions,
    )
    db.add(db_profile)
    db.flush()
    sync_donor_last_donation_date(current_user.id, db)
    db.commit()
    db.refresh(db_profile)
    return db_profile


@router.get("/eligibility", response_model=DonorEligibilityResponse)
def get_my_donor_eligibility(
    *,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_donor_user),
) -> Any:
    """Get the current donor's centralized whole-blood cooldown and repeat donation eligibility status."""
    profile = db.query(DonorProfile).filter(DonorProfile.user_id == current_user.id).first()
    if reconcile_verified_history_to_profile(current_user.id, profile, db):
        db.commit()
    eligibility = evaluate_donor_eligibility(current_user, db)
    sync_cooldown_completion_notification(current_user, eligibility, db)
    return _to_eligibility_schema(eligibility)


@router.get("/readiness", response_model=DonorReadinessResponse)
def get_my_donor_readiness(
    *,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_donor_user),
) -> Any:
    """Get the current donor's profile completeness, cooldown status, and response readiness."""
    profile = db.query(DonorProfile).filter(DonorProfile.user_id == current_user.id).first()
    if reconcile_verified_history_to_profile(current_user.id, profile, db):
        db.commit()
    readiness = check_donor_profile_completion(current_user, db)
    eligibility = evaluate_donor_eligibility(current_user, db)
    sync_cooldown_completion_notification(current_user, eligibility, db)

    combined_reasons = eligibility.reasons if readiness.is_complete else readiness.reasons
    return DonorReadinessResponse(
        is_active=readiness.is_active,
        has_profile=readiness.has_profile,
        is_complete=readiness.is_complete,
        missing_fields=readiness.missing_fields,
        validation_errors=readiness.validation_errors,
        is_available=readiness.is_available,
        can_respond=eligibility.can_respond,
        reasons=combined_reasons,
        blood_group=readiness.blood_group,
        city=readiness.city,
        weight_kg=readiness.weight_kg,
        eligibility_status=eligibility.eligibility_status,
        is_eligible=eligibility.is_eligible,
        eligibility=_to_eligibility_schema(eligibility),
    )

@router.get("/achievements", response_model=DonorAchievementsResponse)
def get_my_donor_achievements(
    *,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_donor_user),
) -> Any:
    """Get the current donor's earned badges, highest achievement, and milestone progress."""
    return calculate_donor_achievements(current_user.id, db)

@router.get("/me", response_model=DonorProfileResponse)
def get_my_donor_profile(
    *,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_donor_user),
) -> Any:
    """Get the current user's donor profile (automatically synced with verified donation records)."""
    profile = db.query(DonorProfile).filter(DonorProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Donor profile not found.")
    if reconcile_verified_history_to_profile(current_user.id, profile, db):
        db.commit()
        db.refresh(profile)
    return profile


@router.post("/me/confirm-history", response_model=DonorEligibilityResponse)
def confirm_my_donation_history(
    *,
    db: Session = Depends(get_db),
    confirm_in: DonorHistoryConfirmRequest,
    current_user: User = Depends(get_current_donor_user),
) -> Any:
    """
    One-time donation history confirmation for donors with no reliable verified BloodConnect
    records and NULL last_donation_date. Never overwrites verified or recorded history.
    """
    profile = db.query(DonorProfile).filter(DonorProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Donor profile not found.")

    if reconcile_verified_history_to_profile(current_user.id, profile, db):
        db.commit()
        db.refresh(profile)

    if profile.last_donation_date is not None or get_latest_verified_donation_date(current_user.id, db) is not None:
        raise HTTPException(
            status_code=400,
            detail="HISTORY_ALREADY_ESTABLISHED: Verified or recorded donation history already exists and cannot be overwritten.",
        )

    if confirm_in.donation_history_status == DonationHistoryStatus.UNCONFIRMED:
        raise HTTPException(
            status_code=400,
            detail="Please choose First-time donor, Known last donation date, or Unknown history.",
        )

    if (
        confirm_in.donation_history_status == DonationHistoryStatus.KNOWN_DATE
        and confirm_in.last_donation_date is None
    ):
        raise HTTPException(
            status_code=400,
            detail="Please provide your last donation date when selecting 'known_date'.",
        )

    dob = profile.date_of_birth.date() if isinstance(profile.date_of_birth, datetime) else profile.date_of_birth
    apply_donor_history_update(
        profile,
        current_user.id,
        db,
        has_last_date_field=(confirm_in.last_donation_date is not None),
        new_last_date=confirm_in.last_donation_date,
        new_history_status=confirm_in.donation_history_status.value,
        effective_dob=dob,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)

    eligibility = evaluate_donor_eligibility(current_user, db)
    sync_cooldown_completion_notification(current_user, eligibility, db)
    return _to_eligibility_schema(eligibility)


@router.post("/me/external-donation", response_model=DonorEligibilityResponse)
def report_external_donation(
    *,
    db: Session = Depends(get_db),
    report_in: ExternalDonationReportRequest,
    current_user: User = Depends(get_current_donor_user),
) -> Any:
    """
    Safely report a whole-blood donation completed outside BloodConnect.
    Updates cooldown from the external donation date without overwriting or mutating
    any verified BloodConnect DonationRecord rows.
    """
    profile = db.query(DonorProfile).filter(DonorProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Donor profile not found.")

    dob = profile.date_of_birth.date() if isinstance(profile.date_of_birth, datetime) else profile.date_of_birth
    apply_donor_history_update(
        profile,
        current_user.id,
        db,
        has_last_date_field=True,
        new_last_date=report_in.donation_date,
        new_history_status=DonationHistoryStatus.KNOWN_DATE.value,
        effective_dob=dob,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)

    eligibility = evaluate_donor_eligibility(current_user, db)
    sync_cooldown_completion_notification(current_user, eligibility, db)
    return _to_eligibility_schema(eligibility)


@router.put("/me", response_model=DonorProfileResponse)
def update_my_donor_profile(
    *,
    db: Session = Depends(get_db),
    profile_in: DonorProfileUpdate,
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """Update the current user's donor profile with strict anti-tampering and date validations."""
    profile = db.query(DonorProfile).filter(DonorProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Donor profile not found.")

    if profile_in.weight_kg is not None and profile_in.weight_kg < 45:
        raise HTTPException(status_code=400, detail="Weight must be at least 45kg to donate.")

    today = date.today()
    effective_dob = profile.date_of_birth
    if isinstance(effective_dob, datetime):
        effective_dob = effective_dob.date()

    if profile_in.date_of_birth:
        dob = profile_in.date_of_birth
        if isinstance(dob, datetime):
            dob = dob.date()
        age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        if age < 18:
            raise HTTPException(status_code=400, detail="Donor must be at least 18 years old to donate.")
        effective_dob = dob

    update_data = profile_in.model_dump(exclude_unset=True)

    # Anti-tampering: prevent gender/eligibility category change after history or commitments exist
    if "gender" in update_data and update_data["gender"] is not None:
        new_gender = (
            update_data["gender"].value
            if hasattr(update_data["gender"], "value")
            else str(update_data["gender"])
        )
        current_gender = (
            profile.gender.value if hasattr(profile.gender, "value") else str(profile.gender)
        )
        if new_gender != current_gender and has_donor_recorded_history_or_commitments(
            current_user.id, profile, db
        ):
            raise HTTPException(
                status_code=400,
                detail=(
                    "ELIGIBILITY_CATEGORY_LOCKED: Gender/eligibility category cannot be changed "
                    "after donation history or active commitments are recorded. Please contact an administrator for corrections."
                ),
            )

    new_hist = None
    if "donation_history_status" in update_data and update_data["donation_history_status"] is not None:
        new_hist = (
            update_data["donation_history_status"].value
            if hasattr(update_data["donation_history_status"], "value")
            else str(update_data["donation_history_status"])
        )

    apply_donor_history_update(
        profile,
        current_user.id,
        db,
        has_last_date_field=("last_donation_date" in update_data),
        new_last_date=update_data.get("last_donation_date"),
        new_history_status=new_hist,
        effective_dob=effective_dob,
    )

    for field, value in update_data.items():
        if field in ("last_donation_date", "donation_history_status"):
            continue
        if hasattr(profile, field):
            if hasattr(value, "value"):  # Enum handling
                setattr(profile, field, value.value)
            else:
                setattr(profile, field, value)

    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile

@router.get("/", response_model=List[DonorProfileResponse])
def search_donors(
    *,
    db: Session = Depends(get_db),
    blood_group: Optional[BloodGroup] = None,
    city: Optional[str] = None,
    is_available: Optional[bool] = Query(default=None, description="Filter by availability"),
    current_user: User = Depends(get_current_requester_user),
) -> Any:
    """Search and filter donor profiles."""
    query = db.query(DonorProfile)
    
    if blood_group:
        query = query.filter(DonorProfile.blood_group == blood_group.value)
    if city:
        query = query.filter(DonorProfile.city.ilike(f"%{city}%"))
    if is_available is not None:
        query = query.filter(DonorProfile.is_available == is_available)
        
    return query.all()
