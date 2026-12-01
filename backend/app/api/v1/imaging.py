"""
Imaging workflow for the radiology technician (X-ray / CT / MRI / ultrasound):
order -> pre-scan safety screening (rules) -> upload image / DICOM -> automatic quality check ->
optional AI second look (chest X-ray, on the technician's click) -> technician releases.
The patient sees their prep instructions, status, a plain summary, and their radiation 'dose passport'.
"""
import io
import logging
import uuid
from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.v1.patients import load_accessible
from app.core import roles
from app.core.deps import get_current_user, require_roles
from app.db.session import get_db
from app.imaging import dicom_utils, qc, triage
from app.models.imaging_study import ImagingStudy
from app.models.lab import LabResult
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.rules import dose, imaging_rules, lab_engine
from app.schemas.imaging import OverrideRequest, PatientStudyOut, ScreeningSubmit, StudyCreate, StudyOut, StudyRelease
from app.services import notify, patient_service
from app.services.audit import audit
from app.services.lab_service import _now
from app.services.storage import CONTENT_TYPES, detect_file_kind, load_decrypted, save_encrypted

logger = logging.getLogger(__name__)
router = APIRouter(tags=["imaging"])
MAX_IMAGE = 60 * 1024 * 1024
VIEW = (UserRole.ADMIN, UserRole.RADIOLOGY_TECH, UserRole.NURSE)


async def _study(db: AsyncSession, sid: uuid.UUID, user: User) -> ImagingStudy:
    s = (await db.execute(select(ImagingStudy).where(ImagingStudy.id == sid, ImagingStudy.organization_id == user.organization_id))).scalar_one_or_none()
    if s is None:
        raise HTTPException(404, "Study not found")
    return s


async def _patient(db: AsyncSession, s: ImagingStudy) -> tuple[Patient, str]:
    p = (await db.execute(select(Patient).where(Patient.id == s.patient_id))).scalar_one()
    return p, (await db.execute(select(User.full_name).where(User.id == p.user_id))).scalar_one()


def _out(s: ImagingStudy, name: str | None) -> StudyOut:
    return StudyOut(id=s.id, patient_id=s.patient_id, patient_name=name, modality=s.modality, body_part=s.body_part, priority=s.priority,
                    indication=s.indication, referring_doctor=s.referring_doctor, status=s.status, screening=s.screening, screening_status=s.screening_status,
                    override_reason=s.override_reason, has_image=bool(s.image_path), image_kind=s.image_kind, qc=s.qc, ai=s.ai,
                    ai_flagged=s.ai_flagged, est_dose_msv=float(s.est_dose_msv or 0), tech_notes=s.tech_notes, patient_summary=s.patient_summary,
                    created_at=s.created_at, imaged_at=s.imaged_at, released_at=s.released_at,
                    prep_instructions=imaging_rules.prep_instructions(s.modality, s.body_part))


async def _latest_egfr(db: AsyncSession, p: Patient) -> float | None:
    """eGFR from the patient's most recent verified creatinine within 90 days (None if none)."""
    row = (await db.execute(select(LabResult).where(LabResult.patient_id == p.id, LabResult.code == "CREAT", LabResult.verified.is_(True),
                                                    LabResult.severity < 3).order_by(LabResult.created_at.desc()).limit(1))).scalar_one_or_none()
    age, sex = patient_service.age_years(p), patient_service.sex_code(p.gender)
    if row is None or age is None or sex is None or row.created_at < _now() - timedelta(days=90):
        return None
    return lab_engine.egfr_ckd_epi_2021(float(row.value), age, sex)


def _screening_ok(s: ImagingStudy) -> bool:
    return s.screening_status == "clear" or bool(s.override_reason)


@router.get("/imaging/questions/{modality}")
async def questions(modality: str, _: User = Depends(require_roles(*roles.STAFF))):
    if modality not in imaging_rules.QUESTIONS:
        raise HTTPException(404, "Unknown modality")
    return {"modality": modality, "questions": imaging_rules.QUESTIONS[modality]}


@router.post("/imaging/studies", response_model=StudyOut, status_code=status.HTTP_201_CREATED)
async def create_study(payload: StudyCreate, user: User = Depends(require_roles(*roles.CAN_ORDER)), db: AsyncSession = Depends(get_db)):
    p = await load_accessible(db, payload.patient_id, user)
    s = ImagingStudy(patient_id=p.id, organization_id=user.organization_id, ordered_by=user.id, modality=payload.modality, body_part=payload.body_part,
                     priority=payload.priority, indication=payload.indication, referring_doctor=payload.referring_doctor)
    db.add(s)
    audit(db, user, "imaging.order", "imaging_studies", s.id)
    await db.commit()
    await db.refresh(s)
    return _out(s, (await _patient(db, s))[1])


@router.get("/imaging/studies", response_model=list[StudyOut])
async def worklist(status_: str | None = Query(default=None, alias="status"), user: User = Depends(require_roles(*roles.STAFF)),
                   db: AsyncSession = Depends(get_db)):
    q = select(ImagingStudy).where(ImagingStudy.organization_id == user.organization_id).order_by((ImagingStudy.priority == "urgent").desc(), ImagingStudy.ai_flagged.desc(), ImagingStudy.created_at).limit(200)
    if status_:
        q = q.where(ImagingStudy.status == status_)
    res = []
    for s in (await db.execute(q)).scalars():
        o = _out(s, (await _patient(db, s))[1])
        if user.role not in VIEW:                 # reception sees the queue only, not clinical details
            o.screening = o.qc = o.ai = o.tech_notes = None
        res.append(o)
    return res


@router.get("/imaging/studies/{sid}", response_model=StudyOut)
async def study_detail(sid: uuid.UUID, user: User = Depends(require_roles(*VIEW)), db: AsyncSession = Depends(get_db)):
    s = await _study(db, sid, user)
    audit(db, user, "imaging.view", "imaging_studies", s.id)
    await db.commit()
    return _out(s, (await _patient(db, s))[1])


@router.post("/imaging/studies/{sid}/screening", response_model=StudyOut)
async def screening(sid: uuid.UUID, payload: ScreeningSubmit, user: User = Depends(require_roles(*roles.RADIOLOGY)), db: AsyncSession = Depends(get_db)):
    s = await _study(db, sid, user)
    if s.status == "released":
        raise HTTPException(409, "Study already released.")
    p, name = await _patient(db, s)
    valid = {q["id"] for q in imaging_rules.QUESTIONS[s.modality]}
    if set(payload.answers) - valid:
        raise HTTPException(422, "Unknown screening question id(s).")
    egfr = await _latest_egfr(db, p)
    ev = imaging_rules.evaluate_screening(s.modality, payload.answers, egfr)
    s.screening = {"answers": payload.answers, **ev}
    s.screening_status = ev["status"]
    s.override_reason = None                      # a new screening must be re-acknowledged
    s.override_by = None
    if s.status == "ordered":
        s.status = "screened"
    audit(db, user, "imaging.screening", "imaging_studies", s.id)
    await db.commit()
    return _out(s, name)


@router.post("/imaging/studies/{sid}/override", response_model=StudyOut)
async def override(sid: uuid.UUID, payload: OverrideRequest, user: User = Depends(require_roles(*roles.RADIOLOGY)), db: AsyncSession = Depends(get_db)):
    """The technician takes responsibility for proceeding despite screening flags. A written reason is mandatory and audited."""
    s = await _study(db, sid, user)
    if s.screening_status not in ("needs_review", "blocked"):
        raise HTTPException(409, "Nothing to override: screening is clear or not done yet.")
    s.override_reason, s.override_by = payload.reason, user.id
    audit(db, user, f"imaging.override_{s.screening_status}", "imaging_studies", s.id)
    await db.commit()
    return _out(s, (await _patient(db, s))[1])


@router.post("/imaging/studies/{sid}/image", response_model=StudyOut)
async def upload_image(sid: uuid.UUID, file: UploadFile = File(...), user: User = Depends(require_roles(*roles.RADIOLOGY)), db: AsyncSession = Depends(get_db)):
    s = await _study(db, sid, user)
    if s.status == "released":
        raise HTTPException(409, "Study already released.")
    if not _screening_ok(s):
        raise HTTPException(409, "Complete the safety screening (and acknowledge any flags) before scanning/uploading.")
    data = await file.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, "File larger than 60 MB")
    kind = detect_file_kind(data)
    if kind not in ("png", "jpeg", "dicom"):
        raise HTTPException(415, "Only PNG, JPEG or DICOM images are accepted.")
    meta, preview = None, None
    try:
        if kind == "dicom":
            preview, meta = await run_in_threadpool(dicom_utils.dicom_to_image, data)
        else:
            preview = Image.open(io.BytesIO(data))
            preview.load()
    except Exception:
        logger.exception("Could not decode uploaded image for study %s", sid)
        raise HTTPException(422, "The file could not be read as an image.")
    s.image_path = save_encrypted("imaging", data)
    s.image_kind, s.image_meta = kind, meta
    s.qc = qc.analyze_image(preview) if s.modality == "xray" else \
        {"verdict": "not_assessed", "issues": [], "metrics": {}, "note": "Automatic quality check is only available for X-ray images."}
    s.ai, s.ai_flagged = None, False
    s.status, s.imaged_at, s.performed_by = "imaged", _now(), user.id
    s.est_dose_msv = dose.estimate_dose_msv(s.modality, s.body_part)
    audit(db, user, "imaging.upload", "imaging_studies", s.id)
    await db.commit()
    return _out(s, (await _patient(db, s))[1])


@router.post("/imaging/studies/{sid}/ai-second-look", response_model=StudyOut)
async def ai_second_look(sid: uuid.UUID, user: User = Depends(require_roles(*roles.RADIOLOGY)), db: AsyncSession = Depends(get_db)):
    s = await _study(db, sid, user)
    p, name = await _patient(db, s)
    if not s.image_path:
        raise HTTPException(409, "Upload the image first.")
    if s.modality != "xray" or s.body_part != "chest":
        raise HTTPException(422, "AI second look is available for chest X-rays only. No validated AI model is included for other studies.")
    try:
        patient_service.assert_ai_consent(p)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    if not triage.available():
        raise HTTPException(503, "The AI imaging library (torch + torchxrayvision) is not installed on this server.")
    try:
        raw = load_decrypted(s.image_path)
    except FileNotFoundError:
        raise HTTPException(410, "The stored image is no longer available on this server.")
    try:
        img = (await run_in_threadpool(dicom_utils.dicom_to_image, raw))[0] if s.image_kind == "dicom" else Image.open(io.BytesIO(raw))
        result = await run_in_threadpool(triage.run_triage, img)
    except Exception:
        logger.exception("AI second look failed for study %s", sid)
        raise HTTPException(502, "The AI model failed to run on this image (first run downloads the model weights, which needs internet).")
    s.ai, s.ai_flagged = result, bool(result["flagged"])
    audit(db, user, "imaging.ai_second_look", "imaging_studies", s.id)
    await db.commit()
    return _out(s, name)


@router.get("/imaging/studies/{sid}/image")
async def get_image(sid: uuid.UUID, format: str = Query(default="preview", pattern="^(preview|original)$"),
                    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Authenticated image download. Staff (radiology/nurse/admin) any time; a patient only their own, only after release."""
    s = await _study(db, sid, user)
    p, _ = await _patient(db, s)
    if user.role == UserRole.PATIENT:
        if p.user_id != user.id or s.status != "released":
            raise HTTPException(403, "Not allowed.")
    elif user.role not in VIEW:
        raise HTTPException(403, "Your role cannot view images.")
    if not s.image_path:
        raise HTTPException(404, "No image uploaded")
    try:
        raw = load_decrypted(s.image_path)
    except FileNotFoundError:
        raise HTTPException(410, "The stored image is no longer available on this server.")
    audit(db, user, "imaging.image_view", "imaging_studies", s.id)
    await db.commit()
    if s.image_kind == "dicom" and format == "preview":
        img, _m = dicom_utils.dicom_to_image(raw)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})
    return Response(raw, media_type=CONTENT_TYPES[s.image_kind], headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/imaging/studies/{sid}/release", response_model=StudyOut)
async def release(sid: uuid.UUID, payload: StudyRelease, user: User = Depends(require_roles(*roles.RADIOLOGY)), db: AsyncSession = Depends(get_db)):
    s = await _study(db, sid, user)
    p, name = await _patient(db, s)
    if s.status != "imaged":
        raise HTTPException(409, "Only an imaged study can be released.")
    if s.qc and s.qc.get("verdict") == "consider_retake" and not payload.acknowledge_retake:
        raise HTTPException(422, "The quality check suggests a retake. Retake, or tick 'keep image' to confirm you reviewed it.")
    label = {"xray": "X-ray", "ct": "CT scan", "mri": "MRI scan", "ultrasound": "ultrasound"}[s.modality]
    when = (s.imaged_at or _now()).strftime("%d %b %Y")
    s.patient_summary = (f"Your {label} ({s.body_part}) was completed on {when}. The images are stored securely in your record. "
                         "Please discuss the result with your physician — this message is not a medical report.\n"
                         f"आपका {label} ({s.body_part}) {when} को पूरा हुआ। छवियाँ आपके रिकॉर्ड में सुरक्षित हैं। "
                         "कृपया परिणाम अपने डॉक्टर से समझें — यह संदेश मेडिकल रिपोर्ट नहीं है।")
    s.tech_notes = payload.tech_notes
    s.status, s.released_at, s.released_by = "released", _now(), user.id
    audit(db, user, "imaging.release", "imaging_studies", s.id)
    await db.commit()
    patient_user = (await db.execute(select(User).where(User.id == p.user_id))).scalar_one()
    await notify.notify_user(db, patient_user, "scan_ready")
    return _out(s, name)


# ---------------- patient-facing ----------------

@router.get("/patients/{patient_id}/imaging", response_model=list[PatientStudyOut])
async def patient_studies(patient_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    p = await load_accessible(db, patient_id, user)
    rows = (await db.execute(select(ImagingStudy).where(ImagingStudy.patient_id == p.id).order_by(ImagingStudy.created_at.desc()).limit(100))).scalars().all()
    out = []
    for s in rows:
        rel = s.status == "released"
        out.append(PatientStudyOut(id=s.id, modality=s.modality, body_part=s.body_part, status=s.status, priority=s.priority, created_at=s.created_at,
                                   released_at=s.released_at, prep_instructions=imaging_rules.prep_instructions(s.modality, s.body_part),
                                   patient_summary=s.patient_summary if rel else None, est_dose_msv=float(s.est_dose_msv or 0) if rel else None,
                                   has_image=bool(s.image_path) and rel))
    return out


@router.get("/patients/{patient_id}/dose-passport")
async def dose_passport(patient_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    p = await load_accessible(db, patient_id, user)
    rows = (await db.execute(select(ImagingStudy).where(ImagingStudy.patient_id == p.id, ImagingStudy.status == "released")
                             .order_by(ImagingStudy.released_at))).scalars().all()
    by_year: dict[int, float] = defaultdict(float)
    exams = []
    for s in rows:
        d = float(s.est_dose_msv or 0)
        by_year[(s.imaged_at or s.released_at).year] += d
        exams.append({"id": str(s.id), "modality": s.modality, "body_part": s.body_part, "date": (s.imaged_at or s.released_at).date().isoformat(), "dose_msv": d})
    total = round(sum(e["dose_msv"] for e in exams), 3)
    return {"exams": exams, "by_year": {str(y): round(v, 3) for y, v in sorted(by_year.items())}, "total_msv": total,
            "equivalent_days_of_natural_background": dose.days_of_background(total),
            "note": "Estimates use typical doses for each type of exam, not a measurement of your personal dose. MRI and ultrasound use no ionising radiation."}
