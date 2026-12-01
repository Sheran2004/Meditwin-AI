"""Simple self-screening tools (published scoring rules; no AI): IDRS diabetes risk, BMI and BP categories."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.patients import load_accessible
from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.models.vitals import Vitals
from app.rules import screening
from app.services.patient_service import sex_code

router = APIRouter(tags=["screening"])


class IdrsRequest(BaseModel):
    age: int = Field(ge=10, le=110)
    waist_cm: float = Field(ge=40, le=200)
    sex: Literal["M", "F"]
    activity: Literal["vigorous", "moderate", "mild", "sedentary"]
    family_history: Literal["none", "one_parent", "both_parents"]


@router.post("/screening/idrs")
async def idrs(payload: IdrsRequest, _: User = Depends(get_current_user)):
    return screening.idrs(payload.age, payload.waist_cm, payload.sex, payload.activity, payload.family_history)


@router.get("/patients/{patient_id}/screening/summary")
async def summary(patient_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    p = await load_accessible(db, patient_id, user)
    out: dict = {"bmi": None, "bmi_category": None, "bp": None, "bp_category": None}
    if p.height_cm and p.weight_kg:
        b = screening.bmi(float(p.height_cm), float(p.weight_kg))
        out["bmi"], out["bmi_category"] = round(b, 1), screening.bmi_category_asia(b)
    v = (await db.execute(select(Vitals).where(Vitals.patient_id == p.id, Vitals.bp_systolic.is_not(None), Vitals.bp_diastolic.is_not(None))
                          .order_by(Vitals.recorded_at.desc()).limit(1))).scalar_one_or_none()
    if v:
        out["bp"] = f"{v.bp_systolic}/{v.bp_diastolic}"
        out["bp_category"] = screening.bp_category(v.bp_systolic, v.bp_diastolic)
    out["sex"] = sex_code(p.gender)
    return out
