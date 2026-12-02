from datetime import timedelta
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Request, status, Query
from app.utils.enums import UserRole
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import settings
from app.core.deps import get_current_user, get_current_active_user
from app.core.rate_limiter import (
    change_password_user_limiter,
    extract_client_ip,
    login_account_limiter,
    login_ip_limiter,
    login_pair_limiter,
    register_ip_limiter,
)
from app.database.database import get_db
from app.models.user import User
from app.schemas.user import UserCreate, UserResponse, UserUpdate
from app.schemas.blood_centre import BloodCentreRegisterRequest, BloodCentreResponse
from app.schemas.auth import (
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    MessageResponse,
    PasswordChangeRequest,
    ResendOtpRequest,
    ResetPasswordRequest,
    VerifyOtpRequest,
    VerifyOtpResponse,
)
from app.schemas.token import Token
from app.models.blood_centre import BloodCentre, BloodCentreStaff
from app.services.password_reset import (
    complete_password_reset,
    request_password_reset_otp,
    verify_password_reset_otp,
)
from app.utils.enums import BloodCentreStaffRole, BloodCentreStatus

router = APIRouter()

@router.post("/register", response_model=UserResponse)
def register(
    *,
    request: Request,
    db: Session = Depends(get_db),
    user_in: UserCreate,
    role: str = Query("donor", description="User role: donor or requester")
) -> Any:
    """
    Register a new user.
    """
    register_ip_limiter.check_and_record(
        db,
        extract_client_ip(request),
        "Too many registration attempts from your network. Please try again later.",
    )
    if role not in [UserRole.DONOR.value, UserRole.REQUESTER.value]:
        raise HTTPException(status_code=400, detail="Invalid role specified. Cannot register as admin.")

    user = db.query(User).filter(User.email == user_in.email).first()
    if user:
        raise HTTPException(
            status_code=400,
            detail="The user with this email already exists in the system.",
        )
    user = User(
        email=user_in.email,
        password_hash=security.get_password_hash(user_in.password),
        full_name=user_in.full_name,
        phone=user_in.phone,
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/register-blood-centre", response_model=BloodCentreResponse, status_code=status.HTTP_201_CREATED)
def register_blood_centre(
    *,
    request: Request,
    db: Session = Depends(get_db),
    centre_in: BloodCentreRegisterRequest,
) -> Any:
    """Register a blood centre account (starts in pending_approval until admin verifies licence)."""
    register_ip_limiter.check_and_record(
        db,
        extract_client_ip(request),
        "Too many registration attempts from your network. Please try again later.",
    )
    if db.query(User).filter(User.email == centre_in.email).first():
        raise HTTPException(
            status_code=400,
            detail="The user with this email already exists in the system.",
        )
    if db.query(BloodCentre).filter(BloodCentre.licence_number == centre_in.licence_number.strip()).first():
        raise HTTPException(
            status_code=400,
            detail="A blood centre with this licence number is already registered.",
        )

    user = User(
        email=centre_in.email,
        password_hash=security.get_password_hash(centre_in.password),
        full_name=centre_in.full_name,
        phone=centre_in.phone,
        role=UserRole.BLOOD_CENTRE.value,
        is_active=True,
        is_verified=False,
    )
    db.add(user)
    db.flush()

    centre = BloodCentre(
        owner_user_id=user.id,
        name=centre_in.centre_name.strip(),
        licence_number=centre_in.licence_number.strip(),
        licence_authority=centre_in.licence_authority.strip() if centre_in.licence_authority else None,
        licence_expiry_date=centre_in.licence_expiry_date,
        contact_phone=centre_in.phone.strip(),
        email=centre_in.email,
        address=centre_in.address.strip(),
        city=centre_in.city.strip(),
        state=centre_in.state.strip() if centre_in.state else None,
        status=BloodCentreStatus.PENDING_APPROVAL.value,
        is_active=True,
    )
    db.add(centre)
    db.flush()

    staff = BloodCentreStaff(
        centre_id=centre.id,
        user_id=user.id,
        staff_role=BloodCentreStaffRole.CENTRE_ADMIN.value,
        can_manage_inventory=True,
        can_verify_donations=True,
        can_manage_requests=True,
        is_active=True,
        created_by=user.id,
    )
    db.add(staff)
    db.commit()
    db.refresh(centre)
    return centre

@router.post("/login", response_model=Token)
def login_access_token(
    request: Request,
    db: Session = Depends(get_db),
    form_data: OAuth2PasswordRequestForm = Depends(),
) -> Any:
    """
    OAuth2 compatible token login, get an access token for future requests.
    """
    client_ip = extract_client_ip(request)
    normalized_username = (form_data.username or "").strip().lower()
    pair_key = f"{client_ip}:{normalized_username}"

    login_ip_limiter.check_and_record(
        db,
        client_ip,
        "Too many login attempts from your network. Please try again later.",
    )
    login_pair_limiter.check_and_record(
        db,
        pair_key,
        "Too many failed login attempts for this account. Please try again later.",
    )
    login_account_limiter.check_and_record(
        db,
        normalized_username,
        "Too many failed login attempts for this account across multiple locations. Please try again later.",
    )

    user = db.query(User).filter(User.email == form_data.username).first()
    if not user or not security.verify_password(form_data.password, user.password_hash):
        raise HTTPException(status_code=400, detail="Incorrect email or password")

    login_pair_limiter.clear(db, pair_key)
    login_account_limiter.clear(db, normalized_username)

    if not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    elif user.role == UserRole.ADMIN.value and not user.is_verified:
        raise HTTPException(status_code=403, detail="Admin account is not verified")
    elif user.role == UserRole.BLOOD_CENTRE.value:
        from app.core.deps import validate_blood_centre_user_access
        validate_blood_centre_user_access(db, user)
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return {
        "access_token": security.create_access_token(
            user.id,
            expires_delta=access_token_expires,
            token_version=user.token_version or 1,
        ),
        "token_type": "bearer",
    }

@router.get("/me", response_model=UserResponse)
def read_current_user(
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """
    Get current user.
    """
    return current_user

@router.put("/me", response_model=UserResponse)
def update_current_user(
    *,
    db: Session = Depends(get_db),
    user_in: UserUpdate,
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """
    Update current user profile.
    """
    if user_in.full_name is not None:
        current_user.full_name = user_in.full_name
    if user_in.phone is not None:
        current_user.phone = user_in.phone

    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    return current_user

@router.post("/change-password")
def change_password(
    *,
    db: Session = Depends(get_db),
    password_in: PasswordChangeRequest,
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """
    Change password for the currently authenticated user.
    Verifies current password, ensures new password meets length rules,
    and prevents reusing the current password.
    """
    user_key = str(current_user.id)
    change_password_user_limiter.check_and_record(
        db,
        user_key,
        "Too many failed password change attempts. Please try again later.",
    )
    if not security.verify_password(password_in.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incorrect current password.",
        )

    change_password_user_limiter.clear(db, user_key)

    if security.verify_password(password_in.new_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password cannot be identical to current password.",
        )

    current_user.password_hash = security.get_password_hash(password_in.new_password)
    db.add(current_user)
    db.commit()
    return {"message": "Password changed successfully."}


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
def forgot_password(
    *,
    request: Request,
    db: Session = Depends(get_db),
    payload: ForgotPasswordRequest,
) -> Any:
    """Request a 6-digit password reset OTP delivered via real Gmail SMTP."""
    return request_password_reset_otp(
        db,
        email=str(payload.email),
        client_ip=extract_client_ip(request),
    )


@router.post("/resend-otp", response_model=ForgotPasswordResponse)
def resend_password_reset_otp(
    *,
    request: Request,
    db: Session = Depends(get_db),
    payload: ResendOtpRequest,
) -> Any:
    """Invalidate previous OTPs and resend a fresh 6-digit OTP after cooldown."""
    return request_password_reset_otp(
        db,
        email=str(payload.email),
        client_ip=extract_client_ip(request),
    )


@router.post("/verify-otp", response_model=VerifyOtpResponse)
def verify_reset_otp(
    *,
    request: Request,
    db: Session = Depends(get_db),
    payload: VerifyOtpRequest,
) -> Any:
    """Verify 6-digit OTP and return a single-use reset authorization token."""
    return verify_password_reset_otp(
        db,
        email=str(payload.email),
        otp_code=payload.otp,
        client_ip=extract_client_ip(request),
    )


@router.post("/reset-password", response_model=MessageResponse)
def reset_password_with_token(
    *,
    request: Request,
    db: Session = Depends(get_db),
    payload: ResetPasswordRequest,
) -> Any:
    """Reset password using single-use authorization token and invalidate active sessions."""
    return complete_password_reset(
        db,
        reset_token=payload.reset_token,
        new_password=payload.new_password,
        confirm_password=payload.confirm_password,
        client_ip=extract_client_ip(request),
    )

