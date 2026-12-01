"""Patient routes. Patients see only themselves; staff can search/view patients (every access is role-checked)."""
import secrets
import string
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import roles
from app.core.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.schemas.patient import (ConsentUpdate, PatientCreate, PatientResponse, PatientUpdate, StaffRegisterPatient,
                                 StaffRegisterResponse)
from app.services import auth_service, patient_service
from app.services.audit import audit
from app.services.patient_service import PatientAccessError, PatientNotFoundError

router = APIRouter(prefix="/patients", tags=["patients"])


def _to_response(p: Patient, u: User) -> PatientResponse:
    return PatientResponse(
        id=p.id, user_id=p.user_id, full_name=u.full_name, email=u.email, date_of_birth=p.date_of_birth, gender=p.gender,
        blood_group=p.blood_group, height_cm=float(p.height_cm) if p.height_cm is not None else None,
        weight_kg=float(p.weight_kg) if p.weight_kg is not None else None,
        emergency_contact_name=p.emergency_contact_name, emergency_contact_phone=p.emergency_contact_phone,
        ai_consent=p.ai_consent, ai_consent_at=p.ai_consent_at, created_at=p.created_at)


async def load_accessible(db: AsyncSession, patient_id: uuid.UUID, user: User) -> Patient:
    """Shared by every module: fetch a patient and enforce 'patients only see themselves'."""
    try:
        p = await patient_service.get_patient_or_raise(db, patient_id)
        patient_service.assert_can_access_patient(user, p)
    except PatientNotFoundError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e))
    except PatientAccessError as e:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(e))
    return p


def _temp_password() -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(12))
        if any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw):
            return pw


@router.post("", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
async def create_my_patient_profile(payload: PatientCreate, current_user: User = Depends(require_roles(UserRole.PATIENT)),
                                    db: AsyncSession = Depends(get_db)) -> PatientResponse:
    """A logged-in patient creates their own profile (one-time setup)."""
    existing = (await db.execute(select(Patient).where(Patient.user_id == current_user.id))).scalar_one_or_none()
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, "Profile already exists")
    data = payload.model_dump()
    consent = data.pop("ai_consent")
    p = await patient_service.create_patient_profile(db, current_user, data)
    if consent:
        p.ai_consent, p.ai_consent_at, p.consent_method = True, datetime.now(timezone.utc).replace(tzinfo=None), "self"
        audit(db, current_user, "consent.grant", "patients", p.id)
        await db.commit()
        await db.refresh(p)
    return _to_response(p, current_user)


@router.post("/register", response_model=StaffRegisterResponse, status_code=status.HTTP_201_CREATED)
async def staff_register_patient(payload: StaffRegisterPatient,
                                 staff: User = Depends(require_roles(UserRole.ADMIN, UserRole.RECEPTION, UserRole.NURSE)),
                                 db: AsyncSession = Depends(get_db)) -> StaffRegisterResponse:
    """Reception/nurse registers a walk-in patient: creates the login + profile and records consent."""
    if payload.ai_consent and not payload.consent_method:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Say how consent was taken (verbal or written).")
    temp = _temp_password()
    try:
        user = await auth_service._create_user(db, payload.email, temp, payload.full_name, UserRole.PATIENT,
                                               must_change=True, actor=staff, org_id=staff.organization_id)
    except auth_service.AuthError as e:
        raise HTTPException(e.status_code, str(e))
    user.phone, user.notify_sms, user.notify_whatsapp, user.notify_email = payload.phone, bool(payload.phone and payload.notify_sms), bool(payload.phone and payload.notify_whatsapp), payload.notify_email
    p = await patient_service.create_patient_profile(db, user, {
        "date_of_birth": payload.date_of_birth, "gender": payload.gender, "blood_group": payload.blood_group,
        "emergency_contact_name": payload.emergency_contact_name, "emergency_contact_phone": payload.emergency_contact_phone})
    if payload.ai_consent:
        p.ai_consent, p.ai_consent_at, p.consent_method = True, datetime.now(timezone.utc).replace(tzinfo=None), payload.consent_method
        audit(db, staff, "consent.grant", "patients", p.id)
    audit(db, staff, "patient.register", "patients", p.id)
    await db.commit()
    await db.refresh(p)
    return StaffRegisterResponse(patient=_to_response(p, user), temporary_password=temp)


@router.get("", response_model=list[PatientResponse])
async def list_patients(q: str | None = Query(default=None, max_length=100), limit: int = Query(default=100, le=200),
                        current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> list[PatientResponse]:
    query = select(Patient, User).join(User, Patient.user_id == User.id).where(Patient.deleted_at.is_(None), Patient.organization_id == current_user.organization_id)
    if current_user.role == UserRole.PATIENT:
        query = query.where(Patient.user_id == current_user.id)
    elif q:
        like = f"%{q.strip()}%"
        query = query.where(or_(User.full_name.ilike(like), User.email.ilike(like)))
    rows = (await db.execute(query.order_by(User.full_name).limit(limit))).all()
    return [_to_response(p, u) for p, u in rows]


@router.get("/{patient_id}", response_model=PatientResponse)
async def get_patient(patient_id: uuid.UUID, current_user: User = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)) -> PatientResponse:
    p = await load_accessible(db, patient_id, current_user)
    u = (await db.execute(select(User).where(User.id == p.user_id))).scalar_one()
    if current_user.role != UserRole.PATIENT:
        audit(db, current_user, "patient.view", "patients", p.id)
        await db.commit()
    return _to_response(p, u)


@router.patch("/{patient_id}", response_model=PatientResponse)
async def update_patient(patient_id: uuid.UUID, payload: PatientUpdate, current_user: User = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)) -> PatientResponse:
    p = await load_accessible(db, patient_id, current_user)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    audit(db, current_user, "patient.update", "patients", p.id)
    await db.commit()
    await db.refresh(p)
    u = (await db.execute(select(User).where(User.id == p.user_id))).scalar_one()
    return _to_response(p, u)


@router.patch("/{patient_id}/consent", response_model=PatientResponse)
async def update_consent(patient_id: uuid.UUID, payload: ConsentUpdate, current_user: User = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)) -> PatientResponse:
    """Patient changes their own AI-processing consent; reception/nurse/admin may record it on their behalf."""
    p = await load_accessible(db, patient_id, current_user)
    if current_user.role == UserRole.PATIENT:
        method = "self"
    elif current_user.role in (UserRole.ADMIN, UserRole.RECEPTION, UserRole.NURSE):
        if payload.consent_method == "self":
            raise HTTPException(422, "Staff must record how consent was taken: verbal or written.")
        method = payload.consent_method
    else:
        raise HTTPException(403, "Your role cannot change consent.")
    p.ai_consent = payload.ai_consent
    p.ai_consent_at = datetime.now(timezone.utc).replace(tzinfo=None) if payload.ai_consent else None
    p.consent_method = method if payload.ai_consent else None
    audit(db, current_user, "consent.grant" if payload.ai_consent else "consent.withdraw", "patients", p.id)
    await db.commit()
    await db.refresh(p)
    u = (await db.execute(select(User).where(User.id == p.user_id))).scalar_one()
    return _to_response(p, u)
