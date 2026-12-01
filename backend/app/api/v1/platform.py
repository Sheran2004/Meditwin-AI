"""Platform administration: create labs (organisations) and their first administrator. Only for platform admins."""
import re
import secrets
import string

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.org import Organization
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.services import auth_service
from app.services.audit import audit

router = APIRouter(prefix="/platform", tags=["platform"])


async def platform_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.ADMIN or not user.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Platform administrators only.")
    return user


def _temp_password() -> str:
    while True:
        pw = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))
        if any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw):
            return pw


class OrgCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(min_length=2, max_length=60, pattern=r"^[a-z0-9][a-z0-9-]*$")
    admin_email: EmailStr
    admin_name: str = Field(min_length=2, max_length=255)


class OrgPatch(BaseModel):
    is_active: bool


@router.get("/orgs")
async def list_orgs(_: User = Depends(platform_admin), db: AsyncSession = Depends(get_db)):
    out = []
    for o in (await db.execute(select(Organization).order_by(Organization.created_at))).scalars():
        users = (await db.execute(select(func.count()).select_from(User).where(User.organization_id == o.id))).scalar_one()
        pats = (await db.execute(select(func.count()).select_from(Patient).where(Patient.organization_id == o.id))).scalar_one()
        out.append({"id": str(o.id), "name": o.name, "slug": o.slug, "is_active": o.is_active, "users": users, "patients": pats})
    return out


@router.post("/orgs", status_code=status.HTTP_201_CREATED)
async def create_org(payload: OrgCreate, admin: User = Depends(platform_admin), db: AsyncSession = Depends(get_db)):
    if (await db.execute(select(Organization).where(Organization.slug == payload.slug))).scalar_one_or_none():
        raise HTTPException(409, "That lab link name is already taken.")
    org = Organization(name=payload.name.strip(), slug=payload.slug)
    db.add(org)
    await db.flush()
    temp = _temp_password()
    try:
        user = await auth_service._create_user(db, payload.admin_email, temp, payload.admin_name, UserRole.ADMIN, must_change=True, actor=admin, org_id=org.id)
    except auth_service.AuthError as e:
        await db.rollback()
        raise HTTPException(e.status_code, str(e))
    audit(db, admin, "platform.create_org", "organizations", org.id)
    await db.commit()
    return {"organization": {"id": str(org.id), "name": org.name, "slug": org.slug}, "admin_email": user.email, "temporary_password": temp,
            "registration_link_path": f"/register?lab={org.slug}", "note": "Shown once. The lab administrator must change it at first sign-in."}


@router.patch("/orgs/{org_id}")
async def set_org_active(org_id: str, payload: OrgPatch, admin: User = Depends(platform_admin), db: AsyncSession = Depends(get_db)):
    import uuid
    try:
        oid = uuid.UUID(org_id)
    except ValueError:
        raise HTTPException(404, "Lab not found")
    org = (await db.execute(select(Organization).where(Organization.id == oid))).scalar_one_or_none()
    if org is None:
        raise HTTPException(404, "Lab not found")
    if org.id == admin.organization_id and not payload.is_active:
        raise HTTPException(409, "You cannot disable your own lab.")
    org.is_active = payload.is_active
    audit(db, admin, "platform.set_org_active", "organizations", org.id)
    await db.commit()
    return {"id": str(org.id), "is_active": org.is_active}
