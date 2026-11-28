"""Phase 9 Blood Centre Integration (BCI) ORM models."""

from datetime import date, datetime, timezone
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.database import Base
from app.utils.enums import (
    AppealStatus,
    AppointmentStatus,
    BloodCentreStaffRole,
    BloodCentreStatus,
    BloodComponent,
    InventoryUnitStatus,
    ReservationStatus,
    ScreeningStatus,
)


class BloodCentre(Base):
    __tablename__ = "blood_centres"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    licence_number: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    licence_authority: Mapped[Optional[str]] = mapped_column(String(200), nullable=True, default=None)
    licence_expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, default=None)
    contact_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str] = mapped_column(String(500), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, default=None)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=BloodCentreStatus.PENDING_APPROVAL.value
    )
    approved_by: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, default=None
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default=None)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    owner_user: Mapped["User"] = relationship("User", foreign_keys=[owner_user_id])
    approver: Mapped[Optional["User"]] = relationship("User", foreign_keys=[approved_by])
    staff_members: Mapped[List["BloodCentreStaff"]] = relationship(
        "BloodCentreStaff", back_populates="centre", cascade="all, delete-orphan"
    )
    inventory_batches: Mapped[List["BloodInventoryBatch"]] = relationship(
        "BloodInventoryBatch", back_populates="centre", cascade="all, delete-orphan"
    )
    reservations: Mapped[List["StockReservation"]] = relationship(
        "StockReservation", back_populates="centre", cascade="all, delete-orphan"
    )
    appeals: Mapped[List["LowStockAppeal"]] = relationship(
        "LowStockAppeal", back_populates="centre", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_blood_centres_city", "city"),
        Index("ix_blood_centres_status", "status"),
    )


class BloodCentreStaff(Base):
    __tablename__ = "blood_centre_staff"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("blood_centres.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    staff_role: Mapped[str] = mapped_column(
        String(32), nullable=False, default=BloodCentreStaffRole.CENTRE_ADMIN.value
    )
    can_manage_inventory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    can_verify_donations: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    can_manage_requests: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    centre: Mapped["BloodCentre"] = relationship("BloodCentre", back_populates="staff_members")
    user: Mapped["User"] = relationship("User", foreign_keys=[user_id])


class BloodInventoryBatch(Base):
    __tablename__ = "blood_inventory_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("blood_centres.id", ondelete="CASCADE"), nullable=False
    )
    blood_group: Mapped[str] = mapped_column(String(8), nullable=False)
    component: Mapped[str] = mapped_column(
        String(32), nullable=False, default=BloodComponent.WHOLE_BLOOD.value
    )
    units_total: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    units_available: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    units_reserved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    units_issued: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    collection_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    screening_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ScreeningStatus.UNSCREENED.value
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=InventoryUnitStatus.UNSCREENED.value
    )
    batch_code: Mapped[str] = mapped_column(String(64), nullable=False)
    source_donation_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("donation_records.id", ondelete="SET NULL"), nullable=True, default=None
    )
    updated_by: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    centre: Mapped["BloodCentre"] = relationship("BloodCentre", back_populates="inventory_batches")

    __table_args__ = (
        UniqueConstraint("centre_id", "batch_code", name="uq_centre_batch_code"),
        CheckConstraint("units_total >= 1", name="ck_batch_units_total_min"),
        CheckConstraint("units_available >= 0", name="ck_batch_units_avail_nonneg"),
        CheckConstraint("units_reserved >= 0", name="ck_batch_units_res_nonneg"),
        CheckConstraint("units_issued >= 0", name="ck_batch_units_iss_nonneg"),
        Index("ix_inventory_centre_bg_comp", "centre_id", "blood_group", "component"),
        Index("ix_inventory_expiry", "expiry_date"),
    )


class StockReservation(Base):
    __tablename__ = "stock_reservations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("blood_requests.id", ondelete="CASCADE"), nullable=False
    )
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("blood_centres.id", ondelete="CASCADE"), nullable=False
    )
    batch_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("blood_inventory_batches.id", ondelete="SET NULL"), nullable=True, default=None
    )
    blood_group: Mapped[str] = mapped_column(String(8), nullable=False)
    component: Mapped[str] = mapped_column(
        String(32), nullable=False, default=BloodComponent.WHOLE_BLOOD.value
    )
    units_requested: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    units_reserved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    units_issued: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ReservationStatus.PENDING_CENTRE.value
    )
    response_deadline_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)
    reserved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)
    issued_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)
    handled_by: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, default=None
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    centre: Mapped["BloodCentre"] = relationship("BloodCentre", back_populates="reservations")
    blood_request: Mapped["BloodRequest"] = relationship("BloodRequest", foreign_keys=[request_id])
    batch: Mapped[Optional["BloodInventoryBatch"]] = relationship("BloodInventoryBatch", foreign_keys=[batch_id])
    handler: Mapped[Optional["User"]] = relationship("User", foreign_keys=[handled_by])

    __table_args__ = (
        Index("ix_stock_res_request_id", "request_id"),
        Index("ix_stock_res_centre_status", "centre_id", "status"),
    )


class LowStockAppeal(Base):
    __tablename__ = "low_stock_appeals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("blood_centres.id", ondelete="CASCADE"), nullable=False
    )
    blood_group: Mapped[str] = mapped_column(String(8), nullable=False)
    component: Mapped[str] = mapped_column(
        String(32), nullable=False, default=BloodComponent.WHOLE_BLOOD.value
    )
    units_needed: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default=None)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default=AppealStatus.OPEN.value)
    created_by: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)

    centre: Mapped["BloodCentre"] = relationship("BloodCentre", back_populates="appeals")


class DonorAppointment(Base):
    __tablename__ = "donor_appointments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    donor_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("blood_centres.id", ondelete="CASCADE"), nullable=False
    )
    request_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("blood_requests.id", ondelete="SET NULL"), nullable=True, default=None
    )
    appeal_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("low_stock_appeals.id", ondelete="SET NULL"), nullable=True, default=None
    )
    scheduled_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=AppointmentStatus.SCHEDULED.value
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default=None)
    donation_record_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("donation_records.id", ondelete="SET NULL"), nullable=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    donor: Mapped["User"] = relationship("User", foreign_keys=[donor_id])
    centre: Mapped["BloodCentre"] = relationship("BloodCentre", foreign_keys=[centre_id])
