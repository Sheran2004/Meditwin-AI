"""Vitals routes: record (nurse / patient / admin), timeline, alerts, and the nurse's ward board."""
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.patients import load_accessible
from app.core import roles
from app.core.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.user import User
from app.schemas.vitals import AlertResponse, BoardRow, News2Info, VitalsCreate, VitalsRecorded, VitalsResponse
from app.services import alert_service, vitals_service

router = APIRouter(tags=["vitals"])


@router.post("/patients/{patient_id}/vitals", response_model=VitalsRecorded, status_code=status.HTTP_201_CREATED)
async def record_vitals(patient_id: uuid.UUID, payload: VitalsCreate, current_user: User = Depends(require_roles(*roles.VITALS_WRITERS)),
                        db: AsyncSession = Depends(get_db)) -> VitalsRecorded:
    await load_accessible(db, patient_id, current_user)
    v, n, breaches = await vitals_service.record_vitals(db, patient_id, payload.model_dump(), current_user)
    alerts = await alert_service.raise_alerts_if_critical(db, patient_id, breaches)
    return VitalsRecorded(vitals=VitalsResponse.model_validate(v), news2=News2Info(**{k: n[k] for k in News2Info.model_fields}),
                          alert_raised=bool(alerts))


@router.get("/patients/{patient_id}/vitals", response_model=list[VitalsResponse])
async def get_timeline(patient_id: uuid.UUID, limit: int = Query(default=50, le=500), current_user: User = Depends(get_current_user),
                       db: AsyncSession = Depends(get_db)) -> list[VitalsResponse]:
    await load_accessible(db, patient_id, current_user)
    return [VitalsResponse.model_validate(x) for x in await vitals_service.get_vitals_timeline(db, patient_id, limit)]


@router.get("/patients/{patient_id}/vitals/alerts", response_model=list[AlertResponse])
async def get_alerts(patient_id: uuid.UUID, current_user: User = Depends(get_current_user),
                     db: AsyncSession = Depends(get_db)) -> list[AlertResponse]:
    await load_accessible(db, patient_id, current_user)
    return [AlertResponse.model_validate(a) for a in await alert_service.list_alerts(db, patient_id)]


@router.get("/vitals/board", response_model=list[BoardRow])
async def board(current_user: User = Depends(require_roles(*roles.STAFF)), db: AsyncSession = Depends(get_db)) -> list[BoardRow]:
    """Ward board: latest reading for every patient, highest NEWS2 first."""
    rows = await vitals_service.ward_board(db, current_user.organization_id)
    return [BoardRow(patient_id=v.patient_id, full_name=name, news2_score=v.news2_score, news2_band=v.news2_band,
                     heart_rate=v.heart_rate, spo2=v.spo2, bp_systolic=v.bp_systolic,
                     temperature=float(v.temperature) if v.temperature is not None else None, recorded_at=v.recorded_at)
            for v, name in rows]
