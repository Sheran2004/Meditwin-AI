"""Operational analytics — every number is a live database aggregate (no mock data)."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import Alert
from app.models.imaging_study import ImagingStudy
from app.models.lab import LabOrder, LabResult
from app.models.patient import Patient
from app.models.user import User
from app.models.vitals import Vitals
from app.services import vitals_service


def _hours(avg) -> float | None:
    return round(avg.total_seconds() / 3600, 1) if avg is not None else None


async def get_overview(db: AsyncSession, org_id) -> dict:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    day = now - timedelta(days=1)
    one = lambda q: db.execute(q)

    users_by_role = {r.value: n for r, n in (await one(select(User.role, func.count()).where(User.is_active.is_(True), User.organization_id == org_id).group_by(User.role))).all()}
    n_patients = (await one(select(func.count()).select_from(Patient).where(Patient.deleted_at.is_(None), Patient.organization_id == org_id))).scalar_one()
    n_consent = (await one(select(func.count()).select_from(Patient).where(Patient.deleted_at.is_(None), Patient.ai_consent.is_(True), Patient.organization_id == org_id))).scalar_one()

    board = await vitals_service.ward_board(db, org_id)
    bands: dict[str, int] = {}
    for v, _name in board:
        bands[v.news2_band or "unscored"] = bands.get(v.news2_band or "unscored", 0) + 1
    vitals_24h = (await one(select(func.count()).select_from(Vitals).join(Patient, Patient.id == Vitals.patient_id).where(Vitals.recorded_at >= day, Patient.organization_id == org_id))).scalar_one()
    alerts_24h = (await one(select(func.count()).select_from(Alert).join(Patient, Patient.id == Alert.patient_id).where(Alert.sent_at >= day, Patient.organization_id == org_id))).scalar_one()
    alerts_by = dict((await one(select(Alert.trigger_vital, func.count()).join(Patient, Patient.id == Alert.patient_id).where(Patient.organization_id == org_id).group_by(Alert.trigger_vital))).all())

    lab_status = dict((await one(select(LabOrder.status, func.count()).where(LabOrder.organization_id == org_id).group_by(LabOrder.status))).all())
    lab_tat = _hours((await one(select(func.avg(LabOrder.released_at - LabOrder.created_at)).where(LabOrder.status == "released", LabOrder.organization_id == org_id))).scalar_one())
    critical = (await one(select(func.count()).select_from(LabResult).join(LabOrder, LabOrder.id == LabResult.order_id).where(LabResult.severity == 2, LabOrder.organization_id == org_id))).scalar_one()
    flagged = (await one(select(func.count()).select_from(LabResult).join(LabOrder, LabOrder.id == LabResult.order_id).where(LabResult.severity >= 1, LabOrder.organization_id == org_id))).scalar_one()
    total_res = (await one(select(func.count()).select_from(LabResult).join(LabOrder, LabOrder.id == LabResult.order_id).where(LabOrder.organization_id == org_id))).scalar_one()
    unverified_ai = (await one(select(func.count()).select_from(LabResult).join(LabOrder, LabOrder.id == LabResult.order_id).where(LabResult.source == "ocr_ai", LabResult.verified.is_(False), LabOrder.organization_id == org_id))).scalar_one()

    img_status = dict((await one(select(ImagingStudy.status, func.count()).where(ImagingStudy.organization_id == org_id).group_by(ImagingStudy.status))).all())
    img_modality = dict((await one(select(ImagingStudy.modality, func.count()).where(ImagingStudy.organization_id == org_id).group_by(ImagingStudy.modality))).all())
    img_tat = _hours((await one(select(func.avg(ImagingStudy.released_at - ImagingStudy.created_at)).where(ImagingStudy.status == "released", ImagingStudy.organization_id == org_id))).scalar_one())
    retake = (await one(select(func.count()).select_from(ImagingStudy).where(ImagingStudy.qc["verdict"].astext == "consider_retake", ImagingStudy.organization_id == org_id))).scalar_one()
    qc_done = (await one(select(func.count()).select_from(ImagingStudy).where(ImagingStudy.qc.is_not(None), ImagingStudy.organization_id == org_id))).scalar_one()
    ai_flagged = (await one(select(func.count()).select_from(ImagingStudy).where(ImagingStudy.ai_flagged.is_(True), ImagingStudy.organization_id == org_id))).scalar_one()
    overrides = (await one(select(func.count()).select_from(ImagingStudy).where(ImagingStudy.override_reason.is_not(None), ImagingStudy.organization_id == org_id))).scalar_one()
    dose_total = float((await one(select(func.coalesce(func.sum(ImagingStudy.est_dose_msv), 0)).where(ImagingStudy.status == "released", ImagingStudy.organization_id == org_id))).scalar_one())

    return {
        "people": {"patients": n_patients, "ai_consent_rate_pct": round(100 * n_consent / n_patients, 1) if n_patients else None, "staff_by_role": users_by_role},
        "monitoring": {"vitals_recorded_24h": vitals_24h, "alerts_24h": alerts_24h, "alerts_by_type": alerts_by, "ward_news2_bands": bands},
        "lab": {"orders_by_status": lab_status, "avg_turnaround_hours": lab_tat, "critical_results": critical,
                "abnormal_rate_pct": round(100 * flagged / total_res, 1) if total_res else None, "ai_read_values_awaiting_verification": unverified_ai},
        "imaging": {"studies_by_status": img_status, "studies_by_modality": img_modality, "avg_turnaround_hours": img_tat,
                    "retake_suggested_pct": round(100 * retake / qc_done, 1) if qc_done else None, "ai_flagged_studies": ai_flagged,
                    "safety_overrides": overrides, "estimated_total_dose_msv": round(dose_total, 2)},
    }
