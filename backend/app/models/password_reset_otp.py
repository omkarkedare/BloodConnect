"""PasswordResetOTP model — stores hashed OTPs and single-use reset authorization tokens."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.database import Base


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PasswordResetOTP(Base):
    __tablename__ = "password_reset_otps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    otp_salt: Mapped[str] = mapped_column(String(64), nullable=False)
    otp_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5, server_default="5")
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_sent_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utcnow_naive)
    otp_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)
    reset_token_hash: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, default=None, index=True)
    reset_token_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)
    reset_completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)
    invalidated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)
    request_ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utcnow_naive)

    user = relationship("User", back_populates="password_reset_otps")

    __table_args__ = (
        Index("ix_password_reset_otps_user_created", "user_id", "created_at"),
        Index("ix_password_reset_otps_email_created", "email", "created_at"),
    )

    def __repr__(self) -> str:
        return f"<PasswordResetOTP(id={self.id}, user_id={self.user_id}, attempts={self.attempts})>"
