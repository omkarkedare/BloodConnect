"""Pydantic schemas for Phase 9 Blood Centre Integration (BCI)."""

from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.utils.enums import (
    BloodCentreStaffRole,
    BloodComponent,
    BloodGroup,
    ScreeningStatus,
)
from app.utils.validators import validate_human_name


class BloodCentreRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=72)
    full_name: str
    phone: str = Field(..., min_length=7, max_length=20)
    centre_name: str = Field(..., min_length=3, max_length=200)
    licence_number: str = Field(..., min_length=3, max_length=100)
    licence_authority: str = Field(..., min_length=2, max_length=200)
    licence_expiry_date: date
    address: str = Field(..., min_length=5, max_length=500)
    city: str = Field(..., min_length=2, max_length=100)
    state: str = Field(..., min_length=2, max_length=100)

    @field_validator("full_name")
    @classmethod
    def validate_owner_name(cls, v: str) -> str:
        return validate_human_name(v, field_label="Representative full name", min_length=2, max_length=150, required=True)

    @field_validator("password")
    @classmethod
    def validate_password_not_blank(cls, v: str) -> str:
        if not v or not v.strip() or len(v.strip()) < 6:
            raise ValueError("Password must be at least 6 non-whitespace characters.")
        return v

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        cleaned = v.strip() if v else ""
        digits = [c for c in cleaned if c.isdigit()]
        if len(digits) < 7 or len(digits) > 15:
            raise ValueError("Contact phone must contain 7 to 15 digits.")
        return cleaned

    @field_validator("centre_name", "licence_authority", "address", "city", "state")
    @classmethod
    def validate_non_empty_text(cls, v: str, info) -> str:
        cleaned = v.strip() if v else ""
        min_len = 5 if info.field_name == "address" else (3 if info.field_name == "centre_name" else 2)
        if len(cleaned) < min_len:
            label = info.field_name.replace("_", " ").capitalize()
            raise ValueError(f"{label} is required and must be at least {min_len} characters.")
        return cleaned

    @field_validator("licence_number")
    @classmethod
    def validate_licence_number(cls, v: str) -> str:
        cleaned = v.strip() if v else ""
        if len(cleaned) < 3 or not any(ch.isalnum() for ch in cleaned):
            raise ValueError("Licence number is required and must contain at least 3 alphanumeric characters.")
        return cleaned

    @field_validator("licence_expiry_date")
    @classmethod
    def validate_licence_expiry(cls, v: date) -> date:
        if v < date.today():
            raise ValueError("Licence expiry date cannot be in the past.")
        return v


class BloodCentreResponse(BaseModel):
    id: int
    owner_user_id: int
    name: str
    licence_number: str
    licence_authority: Optional[str] = None
    licence_expiry_date: Optional[date] = None
    contact_phone: str
    email: str
    address: str
    city: str
    state: Optional[str] = None
    status: str
    approved_by: Optional[int] = None
    approved_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class BloodCentreAdminDecisionRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)


class BloodCentreStaffCreateRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=72)
    full_name: str
    phone: Optional[str] = Field(default=None, max_length=20)
    staff_role: BloodCentreStaffRole
    can_manage_inventory: Optional[bool] = None
    can_verify_donations: Optional[bool] = None
    can_manage_requests: Optional[bool] = None

    @field_validator("full_name")
    @classmethod
    def validate_staff_name(cls, v: str) -> str:
        return validate_human_name(v, field_label="Staff full name", min_length=2, max_length=150, required=True)


class BloodCentreStaffUpdateRequest(BaseModel):
    staff_role: Optional[BloodCentreStaffRole] = None
    can_manage_inventory: Optional[bool] = None
    can_verify_donations: Optional[bool] = None
    can_manage_requests: Optional[bool] = None
    is_active: Optional[bool] = None


class BloodCentreStaffResponse(BaseModel):
    id: int
    centre_id: int
    user_id: int
    full_name: Optional[str] = None
    email: Optional[str] = None
    staff_role: str
    can_manage_inventory: bool
    can_verify_donations: bool
    can_manage_requests: bool
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class InventoryBatchCreateRequest(BaseModel):
    blood_group: BloodGroup
    component: BloodComponent = BloodComponent.WHOLE_BLOOD
    units_total: int = Field(..., ge=1, le=500)
    collection_date: date
    expiry_date: date
    batch_code: str = Field(..., min_length=2, max_length=64)
    screening_status: ScreeningStatus = ScreeningStatus.UNSCREENED
    source_donation_id: Optional[int] = None


class InventoryBatchScreenRequest(BaseModel):
    screening_status: ScreeningStatus


class InventoryBatchResponse(BaseModel):
    id: int
    centre_id: int
    blood_group: str
    component: str
    units_total: int
    units_available: int
    units_reserved: int
    units_issued: int
    usable_units: int = 0
    collection_date: date
    expiry_date: date
    days_to_expiry: int = 0
    is_near_expiry: bool = False
    is_expired: bool = False
    screening_status: str
    status: str
    batch_code: str
    source_donation_id: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True


class ReserveStockRequest(BaseModel):
    batch_id: Optional[int] = None
    units: int = Field(..., ge=1, le=50)
    notes: Optional[str] = Field(default=None, max_length=500)


class IssueStockRequest(BaseModel):
    units: int = Field(..., ge=1, le=50)
    notes: Optional[str] = Field(default=None, max_length=500)


class DeclineReservationRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)


class StockReservationResponse(BaseModel):
    id: int
    request_id: int
    centre_id: int
    centre_name: Optional[str] = None
    centre_city: Optional[str] = None
    centre_address: Optional[str] = None
    centre_state: Optional[str] = None
    centre_phone: Optional[str] = None
    centre_email: Optional[str] = None
    centre_status: Optional[str] = None
    batch_id: Optional[int] = None
    blood_group: str
    component: str
    units_requested: int
    units_reserved: int
    units_issued: int
    status: str
    response_deadline_at: Optional[datetime] = None
    reserved_at: Optional[datetime] = None
    issued_at: Optional[datetime] = None
    notes: Optional[str] = None
    created_at: datetime
    patient_name: Optional[str] = None
    requester_name: Optional[str] = None
    requester_phone: Optional[str] = None
    patient_contact_phone: Optional[str] = None
    hospital_name: Optional[str] = None
    hospital_address: Optional[str] = None
    request_city: Optional[str] = None
    urgency: Optional[str] = None
    contact_phone: Optional[str] = None
    is_confirmed: bool = False
    issued_by_name: Optional[str] = None
    fee_status: str = "no_charge_policy_pending"


class CentreRejectRequestSchema(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)

    class Config:
        from_attributes = True


class MatchingCentreSummary(BaseModel):
    centre_id: int
    centre_name: str
    city: str
    state: Optional[str] = None
    address: str
    contact_phone: str
    email: Optional[str] = None
    centre_status: str = "approved"
    usable_units: int
    exact_group_units: int
    compatible_units: int
    same_city: bool
    fee_policy_status: str = "no_charge_policy_pending"
    estimated_fee_inr: Optional[int] = None


class SelectCentreRequest(BaseModel):
    centre_id: int
    units: Optional[int] = Field(default=None, ge=1, le=50)
    notes: Optional[str] = Field(default=None, max_length=500)


class CentreDiscoveredDonorResponse(BaseModel):
    donor_id: int
    display_name: str
    blood_group: str
    city: str
    is_available: bool
    eligibility_status: str
    days_remaining: int = 0
    last_donation_date: Optional[date] = None


class CentreSettingsUpdateRequest(BaseModel):
    contact_phone: Optional[str] = Field(default=None, min_length=7, max_length=30)
    address: Optional[str] = Field(default=None, min_length=3, max_length=255)
    city: Optional[str] = Field(default=None, min_length=2, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)


class LowStockAppealCreateRequest(BaseModel):
    blood_group: BloodGroup
    component: BloodComponent = BloodComponent.WHOLE_BLOOD
    units_needed: int = Field(..., ge=1, le=100)
    message: Optional[str] = Field(default=None, max_length=500)


class LowStockAppealResponse(BaseModel):
    id: int
    centre_id: int
    centre_name: Optional[str] = None
    blood_group: str
    component: str
    units_needed: int
    city: str
    message: Optional[str] = None
    status: str
    notified_donors: int = 0
    created_at: datetime

    class Config:
        from_attributes = True


class DonorAppointmentCreateRequest(BaseModel):
    centre_id: int
    scheduled_at: datetime
    request_id: Optional[int] = None
    appeal_id: Optional[int] = None
    notes: Optional[str] = Field(default=None, max_length=500)


class DonorAppointmentResponse(BaseModel):
    id: int
    donor_id: int
    donor_name: Optional[str] = None
    donor_blood_group: Optional[str] = None
    donor_phone: Optional[str] = None
    donor_city: Optional[str] = None
    centre_id: int
    centre_name: Optional[str] = None
    centre_city: Optional[str] = None
    request_id: Optional[int] = None
    appeal_id: Optional[int] = None
    scheduled_at: datetime
    status: str
    notes: Optional[str] = None
    donation_record_id: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True


class RejectAppointmentRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class CompleteAppointmentDonationRequest(BaseModel):
    blood_bank_reference: str = Field(..., min_length=3, max_length=100)
    blood_group: Optional[BloodGroup] = None
    units_donated: int = Field(default=1, ge=1, le=5)
    donation_date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=500)


class CentreDonationVerifyRequest(BaseModel):
    blood_bank_reference: str = Field(..., min_length=3, max_length=100)
    units_donated: int = Field(default=1, ge=1, le=10)
    notes: Optional[str] = Field(default=None, max_length=500)


class BloodCentreDashboardResponse(BaseModel):
    centre: BloodCentreResponse
    staff_permissions: BloodCentreStaffResponse
    usable_units_total: int
    unscreened_units_total: int
    near_expiry_batches: int
    expired_batches: int
    pending_reservations: int
    active_reserved_units: int
    issued_units_total: int
    open_appeals: int
    upcoming_appointments: int
    pending_appointments: int = 0
    accepted_appointments: int = 0
    pending_donations_to_verify: int
    matching_open_requests: int = 0
    eligible_donors_count: int = 0
    verified_donations_count: int = 0
    issued_certificates_count: int = 0
    active_reservations: int = 0
    completed_reservations: int = 0
    partial_issues_count: int = 0
    cancelled_reservations_count: int = 0
    expired_reservations_count: int = 0
