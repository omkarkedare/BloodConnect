"""SQLAlchemy ORM models — Phase 3.

All models are imported here so that:
1. SQLAlchemy's Base.metadata registers every table.
2. Alembic autogenerate can discover all models.
3. Relationship strings (e.g. "User") resolve correctly.
"""

from app.models.user import User
from app.models.donor_profile import DonorProfile
from app.models.blood_request import BloodRequest
from app.models.donor_response import DonorResponse
from app.models.donation_record import DonationRecord
from app.models.notification import Notification
from app.models.password_reset_otp import PasswordResetOTP
from app.models.rate_limit_bucket import RateLimitBucket
from app.models.blood_centre import (
    BloodCentre,
    BloodCentreStaff,
    BloodInventoryBatch,
    StockReservation,
    LowStockAppeal,
    DonorAppointment,
)

__all__ = [
    "User",
    "DonorProfile",
    "BloodRequest",
    "DonorResponse",
    "DonationRecord",
    "Notification",
    "PasswordResetOTP",
    "RateLimitBucket",
    "BloodCentre",
    "BloodCentreStaff",
    "BloodInventoryBatch",
    "StockReservation",
    "LowStockAppeal",
    "DonorAppointment",
]
