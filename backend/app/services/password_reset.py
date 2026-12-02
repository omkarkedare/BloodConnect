"""Password reset OTP generation, verification, rate-limiting, and single-use reset service."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import case, func, update
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings
from app.core.rate_limiter import (
    forgot_password_email_cooldown_limiter,
    forgot_password_email_hourly_limiter,
    forgot_password_ip_limiter,
    login_account_limiter,
    reset_password_ip_limiter,
    verify_otp_ip_limiter,
    verify_otp_pair_limiter,
)
from app.models.password_reset_otp import PasswordResetOTP
from app.models.user import User
from app.services.email_service import (
    EmailDeliveryError,
    is_smtp_configured,
    send_password_reset_otp_email,
    verify_smtp_connection,
)


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _hmac_sha256(message: str) -> str:
    key = get_settings().SECRET_KEY.encode("utf-8")
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).hexdigest()


def _hash_otp(salt: str, user_id: int, otp_code: str) -> str:
    return _hmac_sha256(f"otp:{salt}:{user_id}:{otp_code}")


def _hash_reset_token(raw_token: str) -> str:
    return _hmac_sha256(f"reset:{raw_token}")


def _invalidate_active_otps(db: Session, user_id: int, now: datetime) -> None:
    db.execute(
        update(PasswordResetOTP)
        .where(
            PasswordResetOTP.user_id == user_id,
            PasswordResetOTP.invalidated_at.is_(None),
            PasswordResetOTP.reset_completed_at.is_(None),
        )
        .values(invalidated_at=now)
    )


def request_password_reset_otp(db: Session, *, email: str, client_ip: str) -> dict:
    """
    Generate and send a 6-digit password reset OTP via Gmail SMTP.
    Enforces IP rate limits, 60s resend cooldown, hourly account cap,
    previous OTP invalidation, and anti-enumeration guarantees.
    """
    cfg = get_settings()
    normalized_email = _normalize_email(email)
    cooldown_seconds = int(cfg.PASSWORD_RESET_RESEND_COOLDOWN_SECONDS)
    expiry_minutes = int(cfg.PASSWORD_RESET_OTP_EXPIRE_MINUTES)
    hourly_limit = int(cfg.PASSWORD_RESET_MAX_REQUESTS_PER_HOUR)
    max_attempts = int(cfg.PASSWORD_RESET_MAX_ATTEMPTS)

    # 1. IP-based rate limiting (persistent DB-backed)
    forgot_password_ip_limiter.check_and_record(
        db,
        client_ip,
        "Too many password reset requests from your network. Please try again shortly.",
    )

    # 2. Fail fast before user lookup if real SMTP is not configured (no simulation, no enumeration)
    if not is_smtp_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Password reset email service is not configured. Please contact support.",
        )

    # 3. Account/email-level cooldown & hourly rate limiting (evaluated uniformly for all emails)
    forgot_password_email_cooldown_limiter.ensure_allowed(
        db,
        normalized_email,
        f"Please wait {cooldown_seconds} seconds before requesting another verification code.",
    )
    forgot_password_email_hourly_limiter.ensure_allowed(
        db,
        normalized_email,
        "Too many verification code requests for this email. Please try again later.",
    )

    now = _utcnow_naive()
    user: Optional[User] = (
        db.query(User).filter(func.lower(User.email) == normalized_email).first()
    )

    # 4. Also check persisted DB cooldown/hourly window for existing active users (survives restarts)
    if user and user.is_active:
        latest_record: Optional[PasswordResetOTP] = (
            db.query(PasswordResetOTP)
            .filter(PasswordResetOTP.user_id == user.id)
            .order_by(PasswordResetOTP.created_at.desc(), PasswordResetOTP.id.desc())
            .first()
        )
        if latest_record is not None:
            elapsed = (now - latest_record.last_sent_at).total_seconds()
            if elapsed < cooldown_seconds:
                remaining = max(1, int(cooldown_seconds - elapsed))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Please wait {remaining} seconds before requesting another verification code.",
                    headers={"Retry-After": str(remaining)},
                )

        one_hour_ago = now - timedelta(hours=1)
        hourly_count = (
            db.query(PasswordResetOTP)
            .filter(
                PasswordResetOTP.user_id == user.id,
                PasswordResetOTP.created_at >= one_hour_ago,
            )
            .count()
        )
        if hourly_count >= hourly_limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many verification code requests for this email. Please try again later.",
                headers={"Retry-After": "3600"},
            )

        # Invalidate any previously issued OTPs / reset tokens for this user
        _invalidate_active_otps(db, user.id, now)

        otp_code = f"{secrets.randbelow(1_000_000):06d}"
        otp_salt = secrets.token_hex(16)
        otp_hash = _hash_otp(otp_salt, user.id, otp_code)

        otp_record = PasswordResetOTP(
            user_id=user.id,
            email=normalized_email,
            otp_salt=otp_salt,
            otp_hash=otp_hash,
            attempts=0,
            max_attempts=max_attempts,
            expires_at=now + timedelta(minutes=expiry_minutes),
            last_sent_at=now,
            request_ip=client_ip[:45] if client_ip else None,
            created_at=now,
        )
        db.add(otp_record)
        db.commit()
        db.refresh(otp_record)

        try:
            send_password_reset_otp_email(
                recipient_email=user.email,
                recipient_name=user.full_name,
                otp_code=otp_code,
                expiry_minutes=expiry_minutes,
            )
        except EmailDeliveryError as exc:
            # Never leave an unsent OTP active or consume user cooldown when SMTP fails
            db.delete(otp_record)
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
    else:
        # Perform the exact same SMTP TLS + login check for non-existent/inactive accounts
        # so SMTP auth/connectivity failures cannot be used to enumerate accounts.
        try:
            verify_smtp_connection()
        except EmailDeliveryError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

    # Record cooldown and hourly usage uniformly (prevents account enumeration)
    forgot_password_email_cooldown_limiter.record(db, normalized_email)
    forgot_password_email_hourly_limiter.record(db, normalized_email)

    return {
        "message": "If an active account exists with that email, a 6-digit verification code has been sent.",
        "expires_in_seconds": expiry_minutes * 60,
        "resend_cooldown_seconds": cooldown_seconds,
    }


def verify_password_reset_otp(
    db: Session, *, email: str, otp_code: str, client_ip: str
) -> dict:
    """
    Verify a 6-digit OTP and issue a single-use reset authorization token.
    Enforces max 5 attempts, 5-minute expiry, IP/account throttling, and anti-enumeration.
    """
    cfg = get_settings()
    normalized_email = _normalize_email(email)
    pair_key = f"{client_ip}:{normalized_email}"

    verify_otp_ip_limiter.check_and_record(
        db,
        client_ip,
        "Too many verification attempts from your network. Please try again later.",
    )
    verify_otp_pair_limiter.check_and_record(
        db,
        pair_key,
        "Too many failed verification attempts. Please request a new verification code.",
    )

    now = _utcnow_naive()
    user: Optional[User] = (
        db.query(User).filter(func.lower(User.email) == normalized_email).first()
    )

    invalid_error = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Invalid or expired verification code.",
    )

    if not user or not user.is_active:
        raise invalid_error

    record: Optional[PasswordResetOTP] = (
        db.query(PasswordResetOTP)
        .filter(
            PasswordResetOTP.user_id == user.id,
            PasswordResetOTP.invalidated_at.is_(None),
            PasswordResetOTP.otp_verified_at.is_(None),
            PasswordResetOTP.reset_completed_at.is_(None),
        )
        .order_by(PasswordResetOTP.created_at.desc(), PasswordResetOTP.id.desc())
        .first()
    )

    if record is None or record.expires_at <= now:
        raise invalid_error

    if record.attempts >= record.max_attempts:
        record.invalidated_at = now
        db.commit()
        raise invalid_error

    expected_hash = _hash_otp(record.otp_salt, user.id, otp_code.strip())
    if not hmac.compare_digest(expected_hash, record.otp_hash):
        # Atomic attempt increment prevents concurrent brute-force lost updates
        db.execute(
            update(PasswordResetOTP)
            .where(
                PasswordResetOTP.id == record.id,
                PasswordResetOTP.otp_verified_at.is_(None),
                PasswordResetOTP.invalidated_at.is_(None),
            )
            .values(
                attempts=PasswordResetOTP.attempts + 1,
                invalidated_at=case(
                    (PasswordResetOTP.attempts + 1 >= PasswordResetOTP.max_attempts, now),
                    else_=PasswordResetOTP.invalidated_at,
                ),
            )
        )
        db.commit()
        raise invalid_error

    reset_token_ttl = int(cfg.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES)
    raw_reset_token = secrets.token_urlsafe(32)
    # Atomic single-use OTP claim prevents concurrent verification race conditions
    claim = db.execute(
        update(PasswordResetOTP)
        .where(
            PasswordResetOTP.id == record.id,
            PasswordResetOTP.otp_verified_at.is_(None),
            PasswordResetOTP.invalidated_at.is_(None),
            PasswordResetOTP.reset_completed_at.is_(None),
            PasswordResetOTP.expires_at > now,
            PasswordResetOTP.attempts < PasswordResetOTP.max_attempts,
        )
        .values(
            otp_verified_at=now,
            reset_token_hash=_hash_reset_token(raw_reset_token),
            reset_token_expires_at=now + timedelta(minutes=reset_token_ttl),
        )
    )
    if claim.rowcount != 1:
        db.rollback()
        raise invalid_error

    db.commit()

    verify_otp_pair_limiter.clear(db, pair_key)

    return {
        "message": "Verification code confirmed. You may now set a new password.",
        "reset_token": raw_reset_token,
        "expires_in_seconds": reset_token_ttl * 60,
    }


def complete_password_reset(
    db: Session,
    *,
    reset_token: str,
    new_password: str,
    confirm_password: str,
    client_ip: str,
) -> dict:
    """
    Complete password reset using a verified, single-use reset authorization token.
    Updates password hash securely and bumps token_version to invalidate existing sessions.
    """
    reset_password_ip_limiter.check_and_record(
        db,
        client_ip,
        "Too many password reset attempts from your network. Please try again shortly.",
    )

    if new_password != confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password and confirm password do not match.",
        )

    now = _utcnow_naive()
    token_hash = _hash_reset_token(reset_token.strip())

    record: Optional[PasswordResetOTP] = (
        db.query(PasswordResetOTP)
        .filter(PasswordResetOTP.reset_token_hash == token_hash)
        .first()
    )

    invalid_session_error = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Invalid or expired password reset authorization. Please verify a new OTP.",
    )

    if (
        record is None
        or record.otp_verified_at is None
        or record.invalidated_at is not None
        or record.reset_completed_at is not None
        or record.reset_token_expires_at is None
        or record.reset_token_expires_at <= now
    ):
        raise invalid_session_error

    user: Optional[User] = db.query(User).filter(User.id == record.user_id).first()
    if not user or not user.is_active:
        raise invalid_session_error

    if security.verify_password(new_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password cannot be identical to your current password.",
        )

    # Atomic single-use claim prevents concurrent double-reset race conditions
    claim = db.execute(
        update(PasswordResetOTP)
        .where(
            PasswordResetOTP.id == record.id,
            PasswordResetOTP.otp_verified_at.is_not(None),
            PasswordResetOTP.reset_completed_at.is_(None),
            PasswordResetOTP.invalidated_at.is_(None),
            PasswordResetOTP.reset_token_expires_at > now,
        )
        .values(reset_completed_at=now)
    )
    if claim.rowcount != 1:
        db.rollback()
        raise invalid_session_error

    user.password_hash = security.get_password_hash(new_password)
    user.token_version = int(user.token_version or 1) + 1
    db.add(user)
    _invalidate_active_otps(db, user.id, now)
    db.commit()
    login_account_limiter.clear(db, _normalize_email(user.email))

    return {
        "message": "Your password has been reset successfully. Please sign in with your new password.",
    }
