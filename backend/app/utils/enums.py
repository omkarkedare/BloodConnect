import enum


class UserRole(str, enum.Enum):
    DONOR = "donor"
    REQUESTER = "requester"
    ADMIN = "admin"
    BLOOD_CENTRE = "blood_centre"


class BloodCentreStatus(str, enum.Enum):
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUSPENDED = "suspended"


class BloodCentreStaffRole(str, enum.Enum):
    CENTRE_ADMIN = "centre_admin"
    INVENTORY_MANAGER = "inventory_manager"
    VERIFICATION_OFFICER = "verification_officer"


class BloodComponent(str, enum.Enum):
    WHOLE_BLOOD = "whole_blood"
    PRBC = "prbc"
    FFP = "ffp"
    PLATELETS = "platelets"
    CRYO = "cryo"


class InventoryUnitStatus(str, enum.Enum):
    UNSCREENED = "unscreened"
    AVAILABLE = "available"
    RESERVED = "reserved"
    ISSUED = "issued"
    EXPIRED = "expired"
    QUARANTINED = "quarantined"


class ScreeningStatus(str, enum.Enum):
    UNSCREENED = "unscreened"
    PASSED = "passed"
    FAILED = "failed"


class ReservationStatus(str, enum.Enum):
    PENDING_CENTRE = "pending_centre"
    RESERVED = "reserved"
    PARTIALLY_ISSUED = "partially_issued"
    ISSUED = "issued"
    DECLINED = "declined"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class AppealStatus(str, enum.Enum):
    OPEN = "open"
    CLOSED = "closed"


class AppointmentStatus(str, enum.Enum):
    SCHEDULED = "scheduled"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"


class BloodGroup(str, enum.Enum):
    A_POSITIVE = "A+"
    A_NEGATIVE = "A-"
    B_POSITIVE = "B+"
    B_NEGATIVE = "B-"
    AB_POSITIVE = "AB+"
    AB_NEGATIVE = "AB-"
    O_POSITIVE = "O+"
    O_NEGATIVE = "O-"


class RequestStatus(str, enum.Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    FULFILLED = "fulfilled"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class UrgencyLevel(str, enum.Enum):
    NORMAL = "normal"
    URGENT = "urgent"
    CRITICAL = "critical"


class ResponseStatus(str, enum.Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class DonationStatus(str, enum.Enum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class Gender(str, enum.Enum):
    MALE = "male"
    FEMALE = "female"
    OTHER = "other"


class DonationHistoryStatus(str, enum.Enum):
    UNCONFIRMED = "unconfirmed"
    FIRST_TIME = "first_time"
    KNOWN_DATE = "known_date"
    UNKNOWN = "unknown"


class EligibilityStatus(str, enum.Enum):
    ELIGIBLE = "eligible"
    IN_COOLDOWN = "in_cooldown"
    PENDING_VERIFICATION = "pending_verification"
    ACTIVE_COMMITMENT = "active_commitment"
    REVIEW_REQUIRED = "review_required"
    INCOMPLETE_PROFILE = "incomplete_profile"


class NotificationType(str, enum.Enum):
    REQUEST_CREATED = "request_created"
    RESPONSE_RECEIVED = "response_received"
    RESPONSE_ACCEPTED = "response_accepted"
    RESPONSE_REJECTED = "response_rejected"
    DONATION_VERIFIED = "donation_verified"
    ACCOUNT_VERIFIED = "account_verified"
    CENTRE_APPROVED = "centre_approved"
    CENTRE_REJECTED = "centre_rejected"
    CENTRE_REQUEST_RECEIVED = "centre_request_received"
    STOCK_RESERVED = "stock_reserved"
    BLOOD_ISSUED = "blood_issued"
    LOW_STOCK_APPEAL = "low_stock_appeal"
    DONATION_APPOINTMENT = "donation_appointment"
    SYSTEM = "system"

