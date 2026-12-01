"""A lab's own settings: letterhead and signature used on printed reports."""
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import roles
from app.core.deps import require_roles
from app.db.session import get_db
from app.models.org import Organization
from app.models.user import User, UserRole
from app.services.audit import audit
from app.services.storage import detect_file_kind, save_encrypted

router = APIRouter(prefix="/org", tags=["organisation"])
ADMIN = Depends(require_roles(UserRole.ADMIN))


class OrgSettings(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    address: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=160)
    accreditation: str | None = Field(default=None, max_length=200)
    report_footer: str | None = Field(default=None, max_length=600)
    signatory_name: str | None = Field(default=None, max_length=160)
    signatory_title: str | None = Field(default=None, max_length=160)
    accession_prefix: str | None = Field(default=None, min_length=1, max_length=8, pattern=r"^[A-Za-z0-9]+$")
    tax_pct: Decimal | None = Field(default=None, ge=0, le=28, decimal_places=2)
    tax_label: str | None = Field(default=None, max_length=40)
    tax_registration: str | None = Field(default=None, max_length=40)
    invoice_footer: str | None = Field(default=None, max_length=300)
    grievance_officer_name: str | None = Field(default=None, max_length=120)
    grievance_officer_email: str | None = Field(default=None, max_length=160)
    retention_years: int | None = Field(default=None, ge=1, le=30)


def _out(o: Organization) -> dict:
    return {"id": str(o.id), "slug": o.slug, "name": o.name, "address": o.address, "phone": o.phone, "email": o.email, "accreditation": o.accreditation,
            "report_footer": o.report_footer, "signatory_name": o.signatory_name, "signatory_title": o.signatory_title,
            "accession_prefix": o.accession_prefix, "tax_pct": str(o.tax_pct), "tax_label": o.tax_label, "tax_registration": o.tax_registration, "invoice_footer": o.invoice_footer,
            "grievance_officer_name": o.grievance_officer_name, "grievance_officer_email": o.grievance_officer_email, "retention_years": o.retention_years, "has_signature": bool(o.signature_path), "registration_link_path": f"/register?lab={o.slug}"}


async def _org(db: AsyncSession, user: User) -> Organization:
    return (await db.execute(select(Organization).where(Organization.id == user.organization_id))).scalar_one()


@router.get("")
async def get_org(user: User = Depends(require_roles(*roles.STAFF)), db: AsyncSession = Depends(get_db)):
    return _out(await _org(db, user))


@router.patch("")
async def update_org(payload: OrgSettings, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    o = await _org(db, admin)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(o, k, (v.strip() or None) if isinstance(v, str) and k != "name" and k != "accession_prefix" else (v.strip() if isinstance(v, str) else v))
    if o.accession_prefix:
        o.accession_prefix = o.accession_prefix.upper()
    audit(db, admin, "org.update_settings", "organizations", o.id)
    await db.commit()
    return _out(o)


@router.post("/signature")
async def upload_signature(file: UploadFile = File(...), admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    data = await file.read(1_000_001)
    if len(data) > 1_000_000:
        raise HTTPException(413, "Signature image must be under 1 MB.")
    if detect_file_kind(data) != "png":
        raise HTTPException(415, "Upload the signature as a PNG image.")
    try:
        import io
        from PIL import Image
        img = Image.open(io.BytesIO(data))
        img.load()
        if img.width > 2000 or img.height > 1000:
            raise ValueError("too large")
    except Exception:
        raise HTTPException(422, "That image could not be read, or is larger than 2000 x 1000 pixels.")
    o = await _org(db, admin)
    o.signature_path = save_encrypted("signatures", data)
    audit(db, admin, "org.upload_signature", "organizations", o.id)
    await db.commit()
    return _out(o)


@router.delete("/signature", status_code=status.HTTP_204_NO_CONTENT)
async def delete_signature(admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    o = await _org(db, admin)
    o.signature_path = None
    audit(db, admin, "org.delete_signature", "organizations", o.id)
    await db.commit()
