from typing import Optional
from datetime import datetime
import re

from pydantic import BaseModel, EmailStr, field_validator, model_validator
from app.utils.validators import validate_human_name


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    full_name: str
    phone: Optional[str] = None
    role: Optional[str] = None

    @field_validator('full_name')
    @classmethod
    def validate_register_full_name(cls, v: str) -> str:
        return validate_human_name(v, field_label='Full name', min_length=2, max_length=150, required=True)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str

    @field_validator('current_password')
    @classmethod
    def validate_current_password(cls, v: str) -> str:
        if not v:
            raise ValueError('Current password is required.')
        if len(v.encode('utf-8')) > 72:
            raise ValueError('Current password exceeds 72-byte cryptographic hashing limit.')
        return v

    @field_validator('new_password')
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        if not v or len(v.strip()) < 8:
            raise ValueError('New password must be at least 8 characters long.')
        if len(v.encode('utf-8')) > 72:
            raise ValueError('New password cannot exceed 72 bytes due to bcrypt hashing limits.')
        return v


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    full_name: str
    phone: Optional[str] = None
    role: Optional[str] = None
    is_active: bool
    is_verified: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        orm_mode = True


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResendOtpRequest(BaseModel):
    email: EmailStr


class VerifyOtpRequest(BaseModel):
    email: EmailStr
    otp: str

    @field_validator("otp")
    @classmethod
    def validate_otp_format(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if not re.fullmatch(r"\d{6}", cleaned):
            raise ValueError("Verification code must be a 6-digit number.")
        return cleaned


class ResetPasswordRequest(BaseModel):
    reset_token: str
    new_password: str
    confirm_password: str

    @field_validator("reset_token")
    @classmethod
    def validate_reset_token(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if len(cleaned) < 16 or len(cleaned) > 256:
            raise ValueError("Invalid password reset authorization token.")
        return cleaned

    @field_validator("new_password")
    @classmethod
    def validate_reset_new_password(cls, v: str) -> str:
        if not v or len(v.strip()) < 8:
            raise ValueError("New password must be at least 8 characters long.")
        if "\x00" in v:
            raise ValueError("New password must not contain NUL bytes.")
        if len(v.encode("utf-8")) > 72:
            raise ValueError("New password cannot exceed 72 bytes due to bcrypt hashing limits.")
        return v

    @model_validator(mode="after")
    def validate_passwords_match(self):
        if self.new_password != self.confirm_password:
            raise ValueError("New password and confirm password do not match.")
        return self


class ForgotPasswordResponse(BaseModel):
    message: str
    expires_in_seconds: int
    resend_cooldown_seconds: int


class VerifyOtpResponse(BaseModel):
    message: str
    reset_token: str
    expires_in_seconds: int


class MessageResponse(BaseModel):
    message: str
