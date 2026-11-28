from typing import Optional
from datetime import date, datetime
from pydantic import BaseModel

from app.utils.enums import BloodGroup, DonationHistoryStatus, Gender

class DonorProfileBase(BaseModel):
    blood_group: BloodGroup
    date_of_birth: date
    gender: Gender
    weight_kg: Optional[float] = None
    address: Optional[str] = None
    city: str
    state: Optional[str] = None
    is_available: bool = True
    medical_conditions: Optional[str] = None

class DonorProfileCreate(DonorProfileBase):
    last_donation_date: Optional[date] = None
    donation_history_status: Optional[DonationHistoryStatus] = None

class DonorProfileUpdate(BaseModel):
    blood_group: Optional[BloodGroup] = None
    date_of_birth: Optional[date] = None
    gender: Optional[Gender] = None
    weight_kg: Optional[float] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    is_available: Optional[bool] = None
    last_donation_date: Optional[date] = None
    donation_history_status: Optional[DonationHistoryStatus] = None
    medical_conditions: Optional[str] = None

class DonorProfileResponse(DonorProfileBase):
    id: int
    user_id: int
    last_donation_date: Optional[date] = None
    donation_history_status: str = "unconfirmed"
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class DonorHistoryConfirmRequest(BaseModel):
    donation_history_status: DonationHistoryStatus
    last_donation_date: Optional[date] = None


class ExternalDonationReportRequest(BaseModel):
    donation_date: date
    hospital_name: Optional[str] = None
    notes: Optional[str] = None

class EmergencyDonorMatchResponse(BaseModel):
    id: int
    user_id: int
    blood_group: BloodGroup
    gender: Gender
    city: Optional[str] = None
    state: Optional[str] = None
    is_available: bool = True
    last_donation_date: Optional[date] = None
    is_same_city: bool = False
    match_type: str = "COMPATIBLE"
    match_reasons: list[str] = []

    class Config:
        from_attributes = True

class AdminDonorResponse(BaseModel):
    id: int
    user_id: int
    profile_id: Optional[int] = None
    full_name: str
    email: str
    phone: Optional[str] = None
    role: str
    is_active: bool
    has_completed_profile: bool
    blood_group: Optional[str] = None
    date_of_birth: Optional[date] = None
    gender: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    is_available: bool = False
    last_donation_date: Optional[date] = None
    donation_history_status: Optional[str] = None
    eligibility_status: str = "incomplete_profile"
    is_eligible: bool = False
    is_first_time_donor: bool = False
    requires_history_confirmation: bool = False
    has_verified_history: bool = False
    cooldown_days: Optional[int] = None
    days_remaining: int = 0
    next_eligible_date: Optional[date] = None
    latest_donation_source: Optional[str] = None
    eligibility_reason: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True

class DonorEligibilityResponse(BaseModel):
    eligibility_status: str
    is_eligible: bool
    can_respond: bool
    is_available: bool = False
    is_profile_complete: bool = False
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
    reasons: list[str] = []
    medical_fitness_disclaimer: str

    class Config:
        from_attributes = True

class DonorReadinessResponse(BaseModel):
    is_active: bool
    has_profile: bool
    is_complete: bool
    missing_fields: list[str] = []
    validation_errors: list[str] = []
    is_available: bool = False
    can_respond: bool = False
    reasons: list[str] = []
    blood_group: Optional[str] = None
    city: Optional[str] = None
    weight_kg: Optional[float] = None
    eligibility_status: Optional[str] = None
    is_eligible: bool = False
    eligibility: Optional[DonorEligibilityResponse] = None

    class Config:
        from_attributes = True

class DonorBadgeModel(BaseModel):
    id: str
    name: str
    threshold: int
    description: str
    is_earned: bool
    progress_count: int
    unlocked_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class NextMilestoneModel(BaseModel):
    badge_id: str
    badge_name: str
    target_count: int
    current_count: int
    remaining_count: int
    progress_percentage: int

    class Config:
        from_attributes = True

class DonorAchievementsResponse(BaseModel):
    total_verified_donations: int
    earned_badges: list[DonorBadgeModel]
    all_badges: list[DonorBadgeModel]
    highest_badge: Optional[DonorBadgeModel] = None
    next_milestone: Optional[NextMilestoneModel] = None

    class Config:
        from_attributes = True
