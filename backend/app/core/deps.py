"""
Shared FastAPI dependencies: current user from the bearer token and role guards.

A user flagged `must_change_password` (e.g. a staff account created by an admin with a temporary
password) can only call the change-password / me / logout endpoints until the password is changed.
"""
import uuid

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decode_token
from app.db.session import get_db
from app.models.user import User, UserRole

oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_V1_PREFIX}/auth/login")


async def _load_user(token: str, db: AsyncSession) -> User:
    err = HTTPException(status.HTTP_401_UNAUTHORIZED, "Could not validate credentials", headers={"WWW-Authenticate": "Bearer"})
    payload = decode_token(token)
    if payload is None or payload.get("type") != "access":
        raise err
    try:
        uid = uuid.UUID(payload.get("sub", ""))
    except ValueError:
        raise err
    user = (await db.execute(select(User).where(User.id == uid))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise err
    return user


async def get_current_user_allow_pwchange(token: str = Depends(oauth2_scheme), db: AsyncSession = Depends(get_db)) -> User:
    return await _load_user(token, db)


async def get_current_user(user: User = Depends(get_current_user_allow_pwchange)) -> User:
    if user.must_change_password:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Password change required before you can continue.")
    if user.mfa_setup_required:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Set up two-step verification before you can continue.")
    return user


def require_roles(*allowed_roles: UserRole):
    async def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role is not allowed to perform this action.")
        return user

    return checker
