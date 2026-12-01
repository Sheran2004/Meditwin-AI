"""Admin: staff account management and audit log. Staff accounts are NEVER self-registered."""
import secrets
import string
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import roles
from app.core.deps import require_roles
from app.db.session import get_db
from app.models.audit_log import AuditLog
from app.models.user import User, UserRole
from app.services import auth_service
from app.services.audit import audit

router = APIRouter(prefix="/admin", tags=["admin"])
ADMIN = Depends(require_roles(UserRole.ADMIN))


def _temp_password() -> str:
    while True:
        pw = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))
        if any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw):
            return pw


class StaffCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=255)
    role: UserRole


class UserPatch(BaseModel):
    is_active: bool | None = None
    role: UserRole | None = None


def _u(u: User) -> dict:
    return {"id": str(u.id), "email": u.email, "full_name": u.full_name, "role": u.role.value, "is_active": u.is_active,
            "must_change_password": u.must_change_password, "locked": bool(u.locked_until), "mfa_enabled": u.mfa_enabled, "email_verified": u.email_verified, "created_at": u.created_at.isoformat() if u.created_at else None}


@router.get("/users")
async def list_users(q: str | None = Query(default=None, max_length=100), role: UserRole | None = None, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    query = select(User).where(User.organization_id == admin.organization_id).order_by(User.created_at.desc()).limit(300)
    if role:
        query = query.where(User.role == role)
    if q:
        query = query.where(User.full_name.ilike(f"%{q}%") | User.email.ilike(f"%{q}%"))
    return [_u(u) for u in (await db.execute(query)).scalars()]


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_staff(payload: StaffCreate, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    if payload.role not in roles.STAFF_CREATABLE:
        raise HTTPException(422, "Patients register themselves or are registered by reception; choose a staff role.")
    temp = _temp_password()
    try:
        u = await auth_service.admin_create_user(db, admin, payload.email, temp, payload.full_name, payload.role)
    except auth_service.AuthError as e:
        raise HTTPException(e.status_code, str(e))
    return {"user": _u(u), "temporary_password": temp, "note": "Shown once. The user must change it at first login."}


@router.patch("/users/{user_id}")
async def patch_user(user_id: uuid.UUID, payload: UserPatch, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    u = (await db.execute(select(User).where(User.id == user_id, User.organization_id == admin.organization_id))).scalar_one_or_none()
    if u is None:
        raise HTTPException(404, "User not found")
    if u.id == admin.id:
        raise HTTPException(409, "You cannot change your own role or active status.")
    if payload.role is not None:
        if payload.role == UserRole.PATIENT or u.role == UserRole.PATIENT:
            raise HTTPException(422, "Patient accounts cannot be converted to or from staff roles.")
        u.role = payload.role
    if payload.is_active is not None:
        u.is_active = payload.is_active
        if not payload.is_active:
            await auth_service._revoke_all(db, u.id)
    audit(db, admin, "admin.update_user", "users", u.id)
    await db.commit()
    return _u(u)


@router.post("/users/{user_id}/reset-password")
async def reset_password(user_id: uuid.UUID, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    u = (await db.execute(select(User).where(User.id == user_id, User.organization_id == admin.organization_id))).scalar_one_or_none()
    if u is None:
        raise HTTPException(404, "User not found")
    temp = _temp_password()
    await auth_service.admin_reset_password(db, admin, u, temp)
    return {"temporary_password": temp, "note": "Shown once. The user must change it at next login."}


@router.post("/users/{user_id}/reset-mfa")
async def reset_mfa(user_id: uuid.UUID, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    """For a lost phone: removes two-step verification so the person can enrol again after signing in."""
    u = (await db.execute(select(User).where(User.id == user_id, User.organization_id == admin.organization_id))).scalar_one_or_none()
    if u is None:
        raise HTTPException(404, "User not found")
    u.mfa_enabled, u.mfa_secret_enc, u.mfa_recovery, u.mfa_last_step = False, None, None, None
    await auth_service._revoke_all(db, u.id)
    audit(db, admin, "admin.reset_mfa", "users", u.id)
    await db.commit()
    return _u(u)


@router.get("/notifications")
async def notification_log(limit: int = Query(default=100, le=300), admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    from app.models.org import Notification
    rows = (await db.execute(select(Notification).where(Notification.organization_id == admin.organization_id).order_by(Notification.created_at.desc()).limit(limit))).scalars().all()
    return [{"at": n.created_at.isoformat(), "channel": n.channel, "template": n.template, "status": n.status, "error": n.error, "to": n.to_addr[:3] + "***" + n.to_addr[-4:]} for n in rows]


@router.get("/audit")
async def audit_log(limit: int = Query(default=100, le=500), action: str | None = Query(default=None, max_length=60), admin: User = ADMIN,
                    db: AsyncSession = Depends(get_db)):
    q = (select(AuditLog, User.email).join(User, User.id == AuditLog.user_id, isouter=True)
         .where(or_(AuditLog.organization_id == admin.organization_id, User.organization_id == admin.organization_id))
         .order_by(AuditLog.timestamp.desc()).limit(limit))
    if action:
        q = q.where(AuditLog.action.ilike(f"{action}%"))
    return [{"at": a.timestamp.isoformat(), "user": email, "action": a.action, "resource": a.resource, "resource_id": a.resource_id}
            for a, email in (await db.execute(q)).all()]
