"""Request/response schemas for the auth API."""
import uuid

from pydantic import BaseModel, EmailStr, Field, ValidationInfo, field_validator

from app.core.security import password_problems
from app.models.user import UserRole


def _strong(v: str, info: ValidationInfo) -> str:
    problems = password_problems(v, str(info.data.get("email", "")))
    if problems:
        raise ValueError("Password must have: " + ", ".join(problems))
    return v


class RegisterRequest(BaseModel):
    """Public self-registration — always creates a PATIENT. Any 'role' sent by a client is ignored."""
    email: EmailStr
    password: str = Field(max_length=128)
    full_name: str = Field(min_length=2, max_length=255)
    lab: str | None = Field(default=None, max_length=60, description="Lab slug from the lab's registration link")

    _pw = field_validator("password")(_strong)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    must_change_password: bool = False


class LoginResponse(BaseModel):
    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str = "bearer"
    must_change_password: bool = False
    mfa_required: bool = False
    mfa_token: str | None = None


class MfaVerifyRequest(BaseModel):
    mfa_token: str
    code: str = Field(min_length=6, max_length=12)


class MfaSetupRequest(BaseModel):
    password: str = Field(max_length=128)


class MfaEnableRequest(BaseModel):
    code: str = Field(min_length=6, max_length=8)


class MfaDisableRequest(BaseModel):
    password: str = Field(max_length=128)
    code: str = Field(min_length=6, max_length=12)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(max_length=128)


class TokenOnly(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class NotificationPrefs(BaseModel):
    phone: str | None = Field(default=None, pattern=r"^\+[1-9]\d{7,14}$", description="E.164, e.g. +919876543210")
    notify_email: bool = False
    notify_sms: bool = False
    notify_whatsapp: bool = False


class RefreshRequest(BaseModel):
    refresh_token: str


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(max_length=128)


class UserResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool
    must_change_password: bool = False
    email_verified: bool = True
    mfa_enabled: bool = False
    mfa_setup_required: bool = False
    is_platform_admin: bool = False
    organization_name: str | None = None
    phone: str | None = None
    notify_email: bool = False
    notify_sms: bool = False
    notify_whatsapp: bool = False

    model_config = {"from_attributes": True}
