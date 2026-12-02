from typing import Generator, Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.database import get_db
from app.models.user import User
from app.schemas.token import TokenPayload

reusable_oauth2 = OAuth2PasswordBearer(
    tokenUrl="/api/auth/login"
)

reusable_oauth2_optional = OAuth2PasswordBearer(
    tokenUrl="/api/auth/login",
    auto_error=False,
)

def get_optional_current_user(
    db: Session = Depends(get_db),
    token: Optional[str] = Depends(reusable_oauth2_optional),
) -> Optional[User]:
    """Extract authenticated user if valid token is provided; otherwise returns None without error."""
    if not token:
        return None
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]
        )
        token_data = TokenPayload(**payload)
        user = db.query(User).filter(User.id == token_data.sub).first()
        token_tv = token_data.tv if token_data.tv is not None else 1
        if user and user.is_active and token_tv == (user.token_version or 1):
            return user
    except Exception:
        pass
    return None

def get_current_user(
    db: Session = Depends(get_db), token: str = Depends(reusable_oauth2)
) -> User:
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]
        )
        token_data = TokenPayload(**payload)
    except (JWTError, ValidationError):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Could not validate credentials",
        )
    user = db.query(User).filter(User.id == token_data.sub).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    token_tv = token_data.tv if token_data.tv is not None else 1
    if token_tv != (user.token_version or 1):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Could not validate credentials",
        )
    return user

from app.utils.enums import UserRole


def is_verified_admin(user: Optional[User]) -> bool:
    """Return True only when user is an active, verified administrator."""
    return bool(
        user is not None
        and user.is_active
        and user.is_verified
        and user.role == UserRole.ADMIN.value
    )


def validate_blood_centre_user_access(db: Session, user: User):
    """Ensure a blood_centre user belongs to an active, approved, licence-valid centre."""
    from datetime import date as _date
    from app.models.blood_centre import BloodCentreStaff
    from app.utils.enums import BloodCentreStatus

    staff = (
        db.query(BloodCentreStaff)
        .filter(
            BloodCentreStaff.user_id == user.id,
            BloodCentreStaff.is_active == True,
        )
        .first()
    )
    if not staff or not staff.centre or not staff.centre.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active blood centre staff assignment not found or centre is inactive.",
        )
    centre = staff.centre
    if centre.status != BloodCentreStatus.APPROVED.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"BLOOD_CENTRE_NOT_APPROVED: Centre status is '{centre.status}'. Admin approval required.",
        )
    if centre.licence_expiry_date is not None and centre.licence_expiry_date < _date.today():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="BLOOD_CENTRE_LICENCE_EXPIRED: Centre licence has expired.",
        )
    return staff


def get_current_active_user(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    if not current_user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    if current_user.role == UserRole.ADMIN.value and not current_user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin account is not verified",
        )
    if current_user.role == UserRole.BLOOD_CENTRE.value:
        validate_blood_centre_user_access(db, current_user)
    return current_user


def get_current_admin_user(
    current_user: User = Depends(get_current_active_user),
) -> User:
    if current_user.role != UserRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The user doesn't have enough privileges"
        )
    if not current_user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin account is not verified",
        )
    return current_user

def get_current_donor_user(
    current_user: User = Depends(get_current_active_user),
) -> User:
    if current_user.role != UserRole.DONOR.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The user doesn't have enough privileges"
        )
    return current_user

def get_current_requester_user(
    current_user: User = Depends(get_current_active_user),
) -> User:
    if current_user.role != UserRole.REQUESTER.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The user doesn't have enough privileges"
        )
    return current_user


def get_current_blood_centre_staff(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    if current_user.role != UserRole.BLOOD_CENTRE.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Blood centre privileges required.",
        )
    return validate_blood_centre_user_access(db, current_user)


def get_approved_blood_centre_staff(
    staff=Depends(get_current_blood_centre_staff),
):
    from datetime import date as _date
    from app.utils.enums import BloodCentreStatus

    centre = staff.centre
    if centre.status != BloodCentreStatus.APPROVED.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"BLOOD_CENTRE_NOT_APPROVED: Centre status is '{centre.status}'. Admin approval required.",
        )
    if centre.licence_expiry_date is not None and centre.licence_expiry_date < _date.today():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="BLOOD_CENTRE_LICENCE_EXPIRED: Centre licence has expired.",
        )
    return staff


def require_centre_permission(perm_attr: str):
    def _dep(staff=Depends(get_approved_blood_centre_staff)):
        if not getattr(staff, perm_attr, False):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required blood centre permission: {perm_attr}.",
            )
        return staff
    return _dep


def require_centre_admin(staff=Depends(get_approved_blood_centre_staff)):
    from app.utils.enums import BloodCentreStaffRole

    if staff.staff_role != BloodCentreStaffRole.CENTRE_ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Blood centre primary admin role required.",
        )
    return staff
