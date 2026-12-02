from datetime import datetime, timedelta, timezone
import re
from typing import Any, Optional, Union

import bcrypt
from jose import jwt

from app.core.config import settings

BCRYPT_ROUNDS = 12
_BCRYPT_HASH_RE = re.compile(r"^\$2[aby]\$(?:0[4-9]|[12]\d|3[01])\$[./A-Za-z0-9]{53}$")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash safely."""
    if not isinstance(plain_password, str) or not isinstance(hashed_password, str):
        return False
    if "\x00" in plain_password or not _BCRYPT_HASH_RE.fullmatch(hashed_password):
        return False
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except (ValueError, TypeError):
        return False


def get_password_hash(password: str) -> str:
    """Hash a plaintext password using bcrypt (cost factor 12)."""
    if not isinstance(password, str):
        raise ValueError("Password must be a string.")
    if "\x00" in password:
        raise ValueError("Password must not contain NUL bytes.")
    salt = bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def create_access_token(
    subject: Union[str, Any],
    expires_delta: Optional[timedelta] = None,
    token_version: int = 1,
) -> str:
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode = {"exp": expire, "sub": str(subject), "tv": int(token_version)}
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt
