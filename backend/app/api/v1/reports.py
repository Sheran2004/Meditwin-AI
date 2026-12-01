"""Outside-report analyser: a patient uploads a lab report from another lab and gets a plain-language explanation."""
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.ai.groq_client import GroqNotConfiguredError
from app.api.v1.patients import load_accessible
from app.core.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.report import Report
from app.models.user import User, UserRole
from app.schemas.report import ReportResponse
from app.services import catalog, patient_service, report_service
from app.services.audit import audit
from app.services.storage import CONTENT_TYPES, detect_file_kind, load_decrypted

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/patients/{patient_id}/reports", tags=["reports"])
MAX_BYTES = 15 * 1024 * 1024
READERS = (UserRole.ADMIN, UserRole.LAB_TECH, UserRole.NURSE)


def _resp(r: Report, patient_id: uuid.UUID) -> ReportResponse:
    return ReportResponse(id=r.id, patient_id=r.patient_id, file_url=f"/api/v1/patients/{patient_id}/reports/{r.id}/file",
                          ai_summary=r.ai_summary, abnormal_values=r.abnormal_values, language=r.language, uploaded_at=r.uploaded_at)


@router.post("", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
async def upload_report(patient_id: uuid.UUID, file: UploadFile = File(...), language: str = Query(default="en", pattern="^(en|hi)$"),
                        user: User = Depends(require_roles(UserRole.PATIENT, UserRole.ADMIN, UserRole.NURSE, UserRole.LAB_TECH)),
                        db: AsyncSession = Depends(get_db)) -> ReportResponse:
    p = await load_accessible(db, patient_id, user)
    try:
        patient_service.assert_ai_consent(p)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File larger than 15 MB")
    kind = detect_file_kind(data)
    if kind not in ("pdf", "png", "jpeg"):
        raise HTTPException(415, "Only PDF, PNG or JPEG files are accepted.")
    name = (await db.execute(select(User.full_name).where(User.id == p.user_id))).scalar_one()
    try:
        cat = await catalog.load_catalogue(db, p.organization_id)
        analysis = await run_in_threadpool(report_service.analyse_bytes, data, kind, p, name, language, cat)
    except GroqNotConfiguredError as e:
        raise HTTPException(503, str(e))
    except Exception:
        logger.exception("Report analysis failed for patient %s", patient_id)
        raise HTTPException(502, "Report analysis failed. Please try again later.")
    rep = await report_service.store_report(db, p, data, kind, analysis, language)
    audit(db, user, "report.upload_analyze", "reports", rep.id)
    await db.commit()
    return _resp(rep, p.id)


@router.get("", response_model=list[ReportResponse])
async def list_patient_reports(patient_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    p = await load_accessible(db, patient_id, user)
    if user.role not in (UserRole.PATIENT, *READERS):
        raise HTTPException(403, "Your role cannot view reports.")
    return [_resp(r, p.id) for r in await report_service.list_reports(db, p.id)]


@router.get("/{report_id}/file")
async def download_report(patient_id: uuid.UUID, report_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    p = await load_accessible(db, patient_id, user)
    if user.role not in (UserRole.PATIENT, *READERS):
        raise HTTPException(403, "Your role cannot view reports.")
    rep = (await db.execute(select(Report).where(Report.id == report_id, Report.patient_id == p.id, Report.deleted_at.is_(None)))).scalar_one_or_none()
    if rep is None:
        raise HTTPException(404, "Report not found")
    try:
        raw = load_decrypted(rep.file_url)
    except FileNotFoundError:
        raise HTTPException(410, "The stored file is no longer available on this server.")
    audit(db, user, "report.download", "reports", rep.id)
    await db.commit()
    return Response(raw, media_type=CONTENT_TYPES.get(detect_file_kind(raw) or "", "application/octet-stream"),
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Disposition": 'inline; filename="report"'})


@router.delete("/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_report(patient_id: uuid.UUID, report_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """The patient (or admin) can remove an uploaded report (soft delete)."""
    p = await load_accessible(db, patient_id, user)
    if user.role not in (UserRole.PATIENT, UserRole.ADMIN):
        raise HTTPException(403, "Only the patient or an admin can delete a report.")
    rep = (await db.execute(select(Report).where(Report.id == report_id, Report.patient_id == p.id, Report.deleted_at.is_(None)))).scalar_one_or_none()
    if rep is None:
        raise HTTPException(404, "Report not found")
    rep.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)
    audit(db, user, "report.delete", "reports", rep.id)
    await db.commit()
