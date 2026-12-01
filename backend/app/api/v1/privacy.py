"""Patient data rights: a copy of your data, and a request to have it erased (decided by an administrator). See services/privacy_service.py."""
import uuid
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.deps import get_current_user, require_roles
from app.core.rate_limit import rate_limit
from app.db.session import get_db
from app.models.audit_log import AuditLog
from app.models.org import Organization
from app.models.patient import Patient
from app.models.privacy import ErasureRequest
from app.models.user import User, UserRole
from app.services import mailer, privacy_service as ps
from app.services.audit import audit

router = APIRouter(tags=["privacy"])
ADMIN = Depends(require_roles(UserRole.ADMIN))
EXPORTS_PER_HOUR = 3


class Reauth(BaseModel):
    password: str = Field(max_length=128)
    code: str | None = Field(default=None, max_length=12)


class ErasureCreate(Reauth):
    reason: str | None = Field(default=None, max_length=500)


class OnBehalf(BaseModel):
    note: str = Field(min_length=5, max_length=500, description="How the request was received (in person, in writing...)")


class Decide(BaseModel):
    action: Literal["reject", "close_account", "erase"]
    note: str = Field(min_length=5, max_length=500)


def _err(e: ps.PrivacyError) -> HTTPException:
    return HTTPException(e.status_code, str(e))


async def _my_patient(db: AsyncSession, user: User) -> Patient:
    if user.role != UserRole.PATIENT:
        raise HTTPException(403, "This is for patients. Staff can export a patient's data from Administration.")
    p = (await db.execute(select(Patient).where(Patient.user_id == user.id, Patient.deleted_at.is_(None)))).scalar_one_or_none()
    if p is None:
        raise HTTPException(404, "No patient record found.")
    return p


async def _org(db: AsyncSession, org_id) -> Organization:
    return (await db.execute(select(Organization).where(Organization.id == org_id))).scalar_one()


async def _too_many_exports(db: AsyncSession, user: User) -> bool:
    n = (await db.execute(select(func.count()).select_from(AuditLog).where(AuditLog.user_id == user.id, AuditLog.action.like("privacy.export%"),
                                                                              AuditLog.timestamp >= ps._now() - timedelta(hours=1)))).scalar_one()
    return n >= EXPORTS_PER_HOUR


def _zip_response(data: bytes) -> Response:
    return Response(data, media_type="application/zip", headers={"Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="my-health-data.zip"'})


# ---------------- notice (public: patients should see it before they register) ----------------

@router.get("/public/privacy-notice", dependencies=[Depends(rate_limit("pnotice", 60, 60))])
async def privacy_notice(lab: str | None = Query(default=None, max_length=60), db: AsyncSession = Depends(get_db)):
    q = select(Organization).where(Organization.is_active.is_(True))
    orgs = (await db.execute(q.where(Organization.slug == lab.lower()) if lab else q.limit(2))).scalars().all()
    if len(orgs) != 1:
        raise HTTPException(404, "Laboratory not found.")
    o = orgs[0]
    return {"laboratory": o.name, "grievance_officer": {"name": o.grievance_officer_name, "email": o.grievance_officer_email}, "retention_years": o.retention_years,
            "rights": ["Get a copy of the personal data we hold about you.", "Correct data that is wrong.", "Ask for your data to be erased. Medical records must be kept for a legal minimum period; we explain what can be erased and when.",
                       "Withdraw consent for AI assistance and for messages at any time.", "Complain to the grievance officer named here."]}


# ---------------- patient: export and erasure requests ----------------

@router.post("/privacy/export")
async def export_mine(payload: Reauth, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    p = await _my_patient(db, user)
    if await _too_many_exports(db, user):
        raise HTTPException(429, f"You can download your data {EXPORTS_PER_HOUR} times an hour. Please try again later.")
    try:
        await ps.reauthenticate(db, user, payload.password, payload.code)
        data = await ps.build_export(db, p)
    except ps.PrivacyError as e:
        raise _err(e)
    audit(db, user, "privacy.export", "patients", p.id)
    await db.commit()
    return _zip_response(data)


@router.post("/admin/patients/{patient_id}/export")
async def export_for_patient(patient_id: uuid.UUID, payload: Reauth, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    """An administrator prepares a patient's data when the patient asks in person or in writing. Needs the administrator's own password."""
    p = (await db.execute(select(Patient).where(Patient.id == patient_id, Patient.organization_id == admin.organization_id))).scalar_one_or_none()
    if p is None:
        raise HTTPException(404, "Patient not found.")
    if await _too_many_exports(db, admin):
        raise HTTPException(429, "Too many exports in the last hour.")
    try:
        await ps.reauthenticate(db, admin, payload.password, payload.code)
        data = await ps.build_export(db, p)
    except ps.PrivacyError as e:
        raise _err(e)
    audit(db, admin, "privacy.export_on_behalf", "patients", p.id)
    await db.commit()
    return _zip_response(data)


def _req_out(r: ErasureRequest) -> dict:
    return {"id": str(r.id), "status": r.status, "reason": r.reason, "decision_note": r.decision_note, "created_at": r.created_at.isoformat(),
            "decided_at": r.decided_at.isoformat() if r.decided_at else None}


@router.post("/privacy/erasure-requests", status_code=status.HTTP_201_CREATED)
async def request_erasure(payload: ErasureCreate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    p = await _my_patient(db, user)
    try:
        await ps.reauthenticate(db, user, payload.password, payload.code)
    except ps.PrivacyError as e:
        raise _err(e)
    open_req = (await db.execute(select(ErasureRequest).where(ErasureRequest.patient_id == p.id, ErasureRequest.status.in_(("pending", "partial"))))).scalars().first()
    if open_req is not None:
        raise HTTPException(409, "You already have a request open.")
    r = ErasureRequest(organization_id=p.organization_id, patient_id=p.id, requested_by=user.id, reason=(payload.reason or "").strip() or None)
    db.add(r)
    await db.flush()
    audit(db, user, "privacy.erasure_request", "erasure_requests", r.id)
    await db.commit()
    org = await _org(db, p.organization_id)
    return {**_req_out(r), "what_happens_next": f"{org.name} reviews your request. Medical records have to be kept for {org.retention_years} years by law, so the lab will tell you what can be erased now and when the rest can be."}


@router.get("/privacy/erasure-requests/mine")
async def my_requests(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    p = await _my_patient(db, user)
    rows = (await db.execute(select(ErasureRequest).where(ErasureRequest.patient_id == p.id).order_by(ErasureRequest.created_at.desc()))).scalars().all()
    return [_req_out(r) for r in rows]


# ---------------- administrators ----------------

@router.post("/admin/patients/{patient_id}/erasure-requests", status_code=status.HTTP_201_CREATED)
async def request_on_behalf(patient_id: uuid.UUID, payload: OnBehalf, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    p = (await db.execute(select(Patient).where(Patient.id == patient_id, Patient.organization_id == admin.organization_id, Patient.deleted_at.is_(None)))).scalar_one_or_none()
    if p is None:
        raise HTTPException(404, "Patient not found.")
    if (await db.execute(select(ErasureRequest).where(ErasureRequest.patient_id == p.id, ErasureRequest.status.in_(("pending", "partial"))))).scalars().first():
        raise HTTPException(409, "A request is already open for this patient.")
    r = ErasureRequest(organization_id=p.organization_id, patient_id=p.id, requested_by=admin.id, reason=f"Received by the lab: {payload.note.strip()}")
    db.add(r)
    await db.flush()
    audit(db, admin, "privacy.erasure_request_on_behalf", "erasure_requests", r.id)
    await db.commit()
    return _req_out(r)


@router.get("/admin/privacy/requests")
async def list_requests(state: str | None = Query(default=None, pattern="^(pending|partial|erased|rejected)$"), admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    q = (select(ErasureRequest, Patient, User.full_name).join(Patient, Patient.id == ErasureRequest.patient_id).join(User, User.id == Patient.user_id)
         .where(ErasureRequest.organization_id == admin.organization_id).order_by(ErasureRequest.created_at.desc()).limit(200))
    if state:
        q = q.where(ErasureRequest.status == state)
    org = await _org(db, admin.organization_id)
    out = []
    for r, p, name in (await db.execute(q)).all():
        item = {**_req_out(r), "patient_id": str(p.id), "patient_name": name}
        if r.status in ("pending", "partial"):
            item["retention"] = await ps.retention_status(db, p, org)
        out.append(item)
    return out


async def _notify_outcome(email: str, lab: str, text: str, contact: str | None) -> None:
    """A plain e-mail to the address the patient had, sent after the decision. It is deliberately not recorded in the message log."""
    body = f"{text}\n\nIf you have questions or want to complain, contact {contact or lab}.\n\n{lab}"
    try:
        await run_in_threadpool(mailer.send_email_sync, email, "Your data request", body)
    except Exception:  # noqa: BLE001  (mail not configured or the address is no longer valid)
        pass


@router.post("/admin/privacy/requests/{request_id}/decide")
async def decide(request_id: uuid.UUID, payload: Decide, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    r = (await db.execute(select(ErasureRequest).where(ErasureRequest.id == request_id, ErasureRequest.organization_id == admin.organization_id).with_for_update())).scalar_one_or_none()
    if r is None:
        raise HTTPException(404, "Request not found.")
    p = (await db.execute(select(Patient).where(Patient.id == r.patient_id))).scalar_one()
    org = await _org(db, admin.organization_id)
    patient_email = (await db.execute(select(User.email).where(User.id == p.user_id))).scalar_one()
    contact = " ".join(x for x in (org.grievance_officer_name, org.grievance_officer_email) if x) or None
    done: dict = {}
    if payload.action == "reject":
        if r.status != "pending":
            raise HTTPException(409, "Only an open request can be rejected.")
        r.status, text = "rejected", f"Your request could not be carried out. Reason: {payload.note.strip()}"
    elif payload.action == "close_account":
        if r.status != "pending":
            raise HTTPException(409, "Only a new request can be handled this way.")
        done = await ps.close_account(db, p)
        r.status, text = "partial", (f"Your account was closed. Your login, contact details and any files you uploaded were deleted. {org.name} must keep your medical records for "
                                     f"{org.retention_years} years; they will be erased after that.")
    else:
        if r.status not in ("pending", "partial"):
            raise HTTPException(409, "This request is already finished.")
        st = await ps.retention_status(db, p, org)
        if not st["can_erase"]:
            raise HTTPException(409, "Full erasure is not allowed yet: " + " ".join(st["blocking_reasons"]))
        done = await ps.erase_patient(db, p)
        r.status, text = "erased", "Your data was erased. Invoices are kept as financial records, without your name."
    r.decision_note, r.decided_by, r.decided_at = payload.note.strip(), admin.id, ps._now()
    audit(db, admin, f"privacy.{payload.action}", "erasure_requests", f"{r.id} " + ",".join(f"{k}={v}" for k, v in done.items() if v))
    await db.commit()
    if "closed-" not in patient_email:
        await _notify_outcome(patient_email, org.name, text, contact)
    return {**_req_out(r), "done": done}
