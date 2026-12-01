"""
Auth service: registration, login with lockout, refresh-token rotation with reuse detection,
logout, password change, and admin-created staff accounts.
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (DUMMY_HASH, create_mfa_token, create_access_token, create_refresh_token, decode_token, hash_password,
                               password_problems, verify_password)
from app.models.audit_log import AuditLog
from app.models.org import AuthToken, Organization
from app.models.refresh_token import RefreshToken
from app.models.user import User, UserRole
from app.services import mfa as mfa_svc
from app.services import notify


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.status_code = status_code


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)  # DB columns are naive UTC


def _audit(db: AsyncSession, user_id, action: str, resource_id: str | None = None):
    db.add(AuditLog(user_id=user_id, action=action, resource="users", resource_id=resource_id))


def _check_password(password: str, email: str):
    problems = password_problems(password, email)
    if problems:
        raise AuthError("Password must have: " + ", ".join(problems) + ".", 422)


async def resolve_org_for_registration(db: AsyncSession, slug: str | None) -> Organization:
    """Public sign-up must land in exactly one lab: by the slug in the registration link, or the only lab that exists."""
    q = select(Organization).where(Organization.is_active.is_(True))
    if slug:
        org = (await db.execute(q.where(Organization.slug == slug.strip().lower()))).scalar_one_or_none()
        if org is None:
            raise AuthError("This registration link is not valid. Ask your lab for the correct link.", 404)
        return org
    orgs = (await db.execute(q.limit(2))).scalars().all()
    if len(orgs) != 1:
        raise AuthError("Please use the registration link your lab gave you.", 422)
    return orgs[0]


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    r = await db.execute(select(User).where(func.lower(User.email) == email.strip().lower()))
    return r.scalar_one_or_none()


async def register_patient(db: AsyncSession, email: str, password: str, full_name: str, org_id) -> User:
    return await _create_user(db, email, password, full_name, UserRole.PATIENT, must_change=False, actor=None, org_id=org_id)


async def admin_create_user(db: AsyncSession, admin: User, email: str, password: str, full_name: str, role: UserRole) -> User:
    user = await _create_user(db, email, password, full_name, role, must_change=True, actor=admin, org_id=admin.organization_id)
    return user


async def _create_user(db, email, password, full_name, role, must_change, actor, org_id) -> User:
    email = email.strip().lower()
    _check_password(password, email)
    if await get_user_by_email(db, email) is not None:
        raise AuthError("An account with this email already exists", 409)
    # An account created by staff is vouched for by that staff member; a self-registered patient must confirm the mailbox.
    user = User(email=email, password_hash=hash_password(password), full_name=full_name.strip(), role=role,
                must_change_password=must_change, organization_id=org_id, email_verified_at=_now() if actor is not None else None)
    db.add(user)
    await db.flush()
    _audit(db, actor.id if actor else user.id, "user.create" if actor else "user.register", str(user.id))
    await db.commit()
    await db.refresh(user)
    return user


async def authenticate_user(db: AsyncSession, email: str, password: str) -> User:
    user = await get_user_by_email(db, email)
    if user is None:
        verify_password(password, DUMMY_HASH)          # equalise timing
        raise AuthError("Invalid email or password")
    now = _now()
    if user.locked_until and user.locked_until > now:
        raise AuthError("Too many failed attempts. Please try again later.", 429)
    if not verify_password(password, user.password_hash):
        user.failed_login_count = (user.failed_login_count or 0) + 1
        if user.failed_login_count >= settings.LOGIN_MAX_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=settings.LOGIN_LOCK_MINUTES)
            user.failed_login_count = 0
            _audit(db, user.id, "auth.lockout", str(user.id))
        await db.commit()
        raise AuthError("Invalid email or password")
    org_active = (await db.execute(select(Organization.is_active).where(Organization.id == user.organization_id))).scalar_one_or_none()
    if not user.is_active or not org_active:
        raise AuthError("Invalid email or password")
    if settings.REQUIRE_EMAIL_VERIFICATION and user.role == UserRole.PATIENT and user.email_verified_at is None:
        raise AuthError("Please confirm your e-mail address first. Use the link we sent you, or ask for a new one.", 403)
    user.failed_login_count = 0
    user.locked_until = None
    _audit(db, user.id, "user.login", str(user.id))
    await db.commit()
    return user


async def issue_tokens(db: AsyncSession, user: User) -> dict:
    refresh, jti, exp = create_refresh_token(str(user.id), user.role.value)
    db.add(RefreshToken(jti=uuid.UUID(jti), user_id=user.id, expires_at=exp.replace(tzinfo=None)))
    await db.commit()
    return {"access_token": create_access_token(str(user.id), user.role.value), "refresh_token": refresh,
            "token_type": "bearer", "must_change_password": user.must_change_password}


async def _revoke_all(db: AsyncSession, user_id) -> None:
    await db.execute(update(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
                     .values(revoked_at=_now()))


async def rotate_refresh_token(db: AsyncSession, refresh_token: str) -> dict:
    bad = AuthError("Session expired. Please sign in again.")
    payload = decode_token(refresh_token)
    if payload is None or payload.get("type") != "refresh":
        raise bad
    try:
        jti = uuid.UUID(payload["jti"])
    except (KeyError, ValueError):
        raise bad
    row = (await db.execute(select(RefreshToken).where(RefreshToken.jti == jti))).scalar_one_or_none()
    if row is None:
        raise bad
    if row.revoked_at is not None:
        # An already-used refresh token came back: possible theft -> kill every session of this user.
        await _revoke_all(db, row.user_id)
        _audit(db, row.user_id, "auth.refresh_reuse_detected", str(row.user_id))
        await db.commit()
        raise bad
    if row.expires_at < _now():
        raise bad
    user = (await db.execute(select(User).where(User.id == row.user_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise bad
    row.revoked_at = _now()
    return await issue_tokens(db, user)


async def logout(db: AsyncSession, refresh_token: str) -> None:
    payload = decode_token(refresh_token)
    if not payload or payload.get("type") != "refresh":
        return
    try:
        jti = uuid.UUID(payload["jti"])
    except (KeyError, ValueError):
        return
    row = (await db.execute(select(RefreshToken).where(RefreshToken.jti == jti))).scalar_one_or_none()
    if row and row.revoked_at is None:
        row.revoked_at = _now()
        _audit(db, row.user_id, "user.logout", str(row.user_id))
        await db.commit()


async def change_password(db: AsyncSession, user: User, current: str, new: str) -> None:
    if not verify_password(current, user.password_hash):
        raise AuthError("Current password is incorrect", 400)
    if verify_password(new, user.password_hash):
        raise AuthError("New password must be different from the current one", 422)
    _check_password(new, user.email)
    user.password_hash = hash_password(new)
    user.must_change_password = False
    await _revoke_all(db, user.id)              # sign out every other session
    _audit(db, user.id, "user.change_password", str(user.id))
    await db.commit()


async def admin_reset_password(db: AsyncSession, admin: User, target: User, temp_password: str) -> None:
    _check_password(temp_password, target.email)
    target.password_hash = hash_password(temp_password)
    target.must_change_password = True
    target.failed_login_count = 0
    target.locked_until = None
    await _revoke_all(db, target.id)
    _audit(db, admin.id, "admin.reset_password", str(target.id))
    await db.commit()


# ---------------- one-time e-mail tokens: password reset and e-mail verification ----------------

TOKEN_MINUTES = {"reset": 30, "verify": 48 * 60}


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


async def _make_token(db: AsyncSession, user: User, purpose: str) -> str:
    await db.execute(update(AuthToken).where(AuthToken.user_id == user.id, AuthToken.purpose == purpose, AuthToken.used_at.is_(None)).values(used_at=_now()))
    raw = secrets.token_urlsafe(32)
    db.add(AuthToken(user_id=user.id, purpose=purpose, token_hash=_hash_token(raw), expires_at=_now() + timedelta(minutes=TOKEN_MINUTES[purpose])))
    await db.flush()
    return raw


async def _use_token(db: AsyncSession, raw: str, purpose: str) -> User:
    bad = AuthError("This link is invalid or has expired. Please request a new one.", 400)
    row = (await db.execute(select(AuthToken).where(AuthToken.token_hash == _hash_token(raw), AuthToken.purpose == purpose))).scalar_one_or_none()
    if row is None or row.used_at is not None or row.expires_at < _now():
        raise bad
    user = (await db.execute(select(User).where(User.id == row.user_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise bad
    row.used_at = _now()
    return user


async def send_verification(db: AsyncSession, user: User) -> None:
    raw = await _make_token(db, user, "verify")
    await db.commit()
    await notify.notify_user(db, user, "verify_email", {"link": f"{settings.PUBLIC_BASE_URL.rstrip('/')}/verify-email?token={raw}"})


async def verify_email(db: AsyncSession, raw: str) -> None:
    user = await _use_token(db, raw, "verify")
    user.email_verified_at = user.email_verified_at or _now()
    _audit(db, user.id, "user.verify_email", str(user.id))
    await db.commit()


async def resend_verification(db: AsyncSession, email: str) -> None:
    user = await get_user_by_email(db, email)
    if user and user.is_active and user.email_verified_at is None:
        await send_verification(db, user)


async def forgot_password(db: AsyncSession, email: str) -> None:
    """Always behaves the same, whether or not the address exists."""
    user = await get_user_by_email(db, email)
    if user is None or not user.is_active:
        verify_password("x", DUMMY_HASH)
        return
    raw = await _make_token(db, user, "reset")
    _audit(db, user.id, "auth.forgot_password", str(user.id))
    await db.commit()
    await notify.notify_user(db, user, "password_reset", {"link": f"{settings.PUBLIC_BASE_URL.rstrip('/')}/reset-password?token={raw}"})


async def reset_password(db: AsyncSession, raw: str, new_password: str) -> None:
    user = await _use_token(db, raw, "reset")
    _check_password(new_password, user.email)
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    user.failed_login_count, user.locked_until = 0, None
    user.email_verified_at = user.email_verified_at or _now()          # they just proved they control the mailbox
    await _revoke_all(db, user.id)
    _audit(db, user.id, "auth.reset_password", str(user.id))
    await db.commit()


# ---------------- two-step verification ----------------

async def _mfa_failure(db: AsyncSession, user: User) -> None:
    user.failed_login_count = (user.failed_login_count or 0) + 1
    if user.failed_login_count >= settings.LOGIN_MAX_ATTEMPTS:
        user.locked_until = _now() + timedelta(minutes=settings.LOGIN_LOCK_MINUTES)
        user.failed_login_count = 0
        _audit(db, user.id, "auth.lockout", str(user.id))
    await db.commit()


def begin_mfa(user: User) -> str:
    return create_mfa_token(str(user.id), user.role.value)


async def complete_mfa_login(db: AsyncSession, mfa_token: str, code: str) -> User:
    bad = AuthError("That code is not correct.")
    payload = decode_token(mfa_token)
    if payload is None or payload.get("type") != "mfa":
        raise AuthError("Your sign-in expired. Please sign in again.")
    user = (await db.execute(select(User).where(User.id == uuid.UUID(payload["sub"])))).scalar_one_or_none()
    if user is None or not user.is_active or not user.mfa_enabled or not user.mfa_secret_enc:
        raise AuthError("Your sign-in expired. Please sign in again.")
    if user.locked_until and user.locked_until > _now():
        raise AuthError("Too many failed attempts. Please try again later.", 429)
    step = mfa_svc.verify_totp(mfa_svc.decrypt_secret(user.mfa_secret_enc), code, user.mfa_last_step)
    if step is not None:
        user.mfa_last_step = step
    else:
        hashed = mfa_svc.hash_recovery(code)
        remaining = list(user.mfa_recovery or [])
        if hashed in remaining:                                  # a recovery code works once
            remaining.remove(hashed)
            user.mfa_recovery = remaining
            _audit(db, user.id, "auth.mfa_recovery_used", str(user.id))
        else:
            await _mfa_failure(db, user)
            raise bad
    user.failed_login_count, user.locked_until = 0, None
    _audit(db, user.id, "user.login", str(user.id))
    await db.commit()
    return user


async def mfa_setup(db: AsyncSession, user: User, password: str) -> dict:
    if not verify_password(password, user.password_hash):
        raise AuthError("Password is incorrect.", 400)
    if user.mfa_enabled:
        raise AuthError("Two-step verification is already on.", 409)
    secret = mfa_svc.new_secret()
    user.mfa_secret_enc = mfa_svc.encrypt_secret(secret)
    await db.commit()
    uri = mfa_svc.provisioning_uri(secret, user.email)
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": mfa_svc.qr_svg(uri)}


async def mfa_enable(db: AsyncSession, user: User, code: str) -> list[str]:
    if user.mfa_enabled or not user.mfa_secret_enc:
        raise AuthError("Start the setup first.", 409)
    step = mfa_svc.verify_totp(mfa_svc.decrypt_secret(user.mfa_secret_enc), code, None)
    if step is None:
        raise AuthError("That code is not correct. Check the time on your phone and try the next code.", 400)
    codes = mfa_svc.new_recovery_codes()
    user.mfa_enabled, user.mfa_last_step, user.mfa_recovery = True, step, [mfa_svc.hash_recovery(c) for c in codes]
    _audit(db, user.id, "auth.mfa_enabled", str(user.id))
    await db.commit()
    return codes


async def mfa_disable(db: AsyncSession, user: User, password: str, code: str) -> None:
    if not user.mfa_enabled:
        raise AuthError("Two-step verification is not on.", 409)
    if settings.REQUIRE_MFA_STAFF and user.role != UserRole.PATIENT:
        raise AuthError("Your lab requires two-step verification for staff; it cannot be turned off.", 409)
    if not verify_password(password, user.password_hash):
        raise AuthError("Password is incorrect.", 400)
    if mfa_svc.verify_totp(mfa_svc.decrypt_secret(user.mfa_secret_enc), code, user.mfa_last_step) is None:
        raise AuthError("That code is not correct.", 400)
    user.mfa_enabled, user.mfa_secret_enc, user.mfa_recovery, user.mfa_last_step = False, None, None, None
    _audit(db, user.id, "auth.mfa_disabled", str(user.id))
    await db.commit()
