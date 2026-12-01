"""
Password hashing, password policy and JWT creation/verification.
Access tokens are short-lived. Refresh tokens carry a unique `jti` that is stored server-side
(see models/refresh_token.py) so they can be rotated on every use and revoked on logout.
"""
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

_COMMON = {"password", "password123", "123456789", "1234567890", "qwerty123", "admin12345", "letmein123",
           "welcome123", "meditwin123", "iloveyou123"}


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


# Used to burn the same CPU time when an email does not exist, so response timing doesn't reveal which emails are registered.
DUMMY_HASH = hash_password("not-a-real-password-just-for-timing")


def password_problems(password: str, email: str = "") -> list[str]:
    """Returns a list of reasons the password is too weak (empty list = acceptable)."""
    problems = []
    if len(password) < 10:
        problems.append("at least 10 characters")
    if len(password) > 128:
        problems.append("at most 128 characters")
    if not re.search(r"[a-z]", password):
        problems.append("a lowercase letter")
    if not re.search(r"[A-Z]", password):
        problems.append("an uppercase letter")
    if not re.search(r"\d", password):
        problems.append("a digit")
    if password.lower() in _COMMON:
        problems.append("not be a commonly used password")
    local = email.split("@")[0].lower() if email else ""
    if local and len(local) >= 4 and local in password.lower():
        problems.append("not contain your email name")
    return problems


def _create_token(subject: str, role: str, expires_delta: timedelta, token_type: Literal["access", "refresh", "mfa"]) -> tuple[str, str, datetime]:
    now = datetime.now(timezone.utc)
    jti = str(uuid.uuid4())
    exp = now + expires_delta
    payload: dict[str, Any] = {"sub": subject, "role": role, "type": token_type, "jti": jti, "iat": now, "exp": exp}
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm="HS256"), jti, exp


def create_access_token(user_id: str, role: str) -> str:
    return _create_token(user_id, role, timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES), "access")[0]


def create_refresh_token(user_id: str, role: str) -> tuple[str, str, datetime]:
    """Returns (token, jti, expires_at_utc) — the caller must persist the jti."""
    return _create_token(user_id, role, timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS), "refresh")


def create_mfa_token(user_id: str, role: str) -> str:
    """Proves the password step succeeded; only good for 5 minutes and only at /auth/mfa/verify."""
    return _create_token(user_id, role, timedelta(minutes=5), "mfa")[0]


def decode_token(token: str) -> dict[str, Any] | None:
    try:
        # one fixed algorithm, never taken from the token or from settings; exp, sub and type must be present
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=["HS256"], options={"require": ["exp", "sub", "type"]})
    except jwt.PyJWTError:
        return None
