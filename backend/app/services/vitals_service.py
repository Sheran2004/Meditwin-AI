"""
Vitals recording. Every reading is scored with NEWS2 (rules/news2.py). A reading that needs urgent
attention (NEWS2 medium/high, any single parameter scoring 3, or an extreme raw value) raises an alert.
"""
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.patient import Patient
from app.models.user import User
from app.models.vitals import Vitals
from app.rules.news2 import compute_news2

# Extreme raw values that always raise an alert regardless of NEWS2 (kept from v1).
EXTREME = {"spo2": {"below": 90}, "heart_rate": {"below": 40, "above": 150},
           "bp_systolic": {"above": 180}, "temperature": {"above": 40.0}}


def extreme_breaches(v: Vitals) -> list[dict]:
    out = []
    for f, r in EXTREME.items():
        val = getattr(v, f, None)
        if val is None:
            continue
        if "below" in r and val < r["below"]:
            out.append({"vital": f, "value": float(val), "rule": f"below {r['below']}"})
        if "above" in r and val > r["above"]:
            out.append({"vital": f, "value": float(val), "rule": f"above {r['above']}"})
    return out


def news2_for(v: Vitals) -> dict:
    return compute_news2(resp_rate=v.respiration, spo2=v.spo2, on_oxygen=bool(v.on_oxygen), systolic_bp=v.bp_systolic,
                         pulse=v.heart_rate, consciousness=v.consciousness or "alert",
                         temperature=float(v.temperature) if v.temperature is not None else None)


async def record_vitals(db: AsyncSession, patient_id: uuid.UUID, data: dict, by: User) -> tuple[Vitals, dict, list[dict]]:
    v = Vitals(patient_id=patient_id, recorded_by=by.id, **data)
    n = news2_for(v)
    v.news2_score, v.news2_band = n["score"], n["band"]
    db.add(v)
    await db.commit()
    await db.refresh(v)
    breaches = extreme_breaches(v)
    if n["needs_alert"]:
        breaches.append({"vital": "news2", "value": float(n["score"]), "rule": f"NEWS2 {n['score']} ({n['band']})"})
    return v, n, breaches


async def get_vitals_timeline(db: AsyncSession, patient_id: uuid.UUID, limit: int = 50) -> list[Vitals]:
    r = await db.execute(select(Vitals).where(Vitals.patient_id == patient_id).order_by(Vitals.recorded_at.desc()).limit(limit))
    return list(r.scalars().all())[::-1]


async def ward_board(db: AsyncSession, org_id) -> list[tuple]:
    """Latest reading per patient, joined with the patient's name."""
    from app.models.user import User as U
    q = (select(Vitals, U.full_name).join(Patient, Patient.id == Vitals.patient_id).join(U, U.id == Patient.user_id)
         .where(Patient.deleted_at.is_(None), Patient.organization_id == org_id).distinct(Vitals.patient_id)
         .order_by(Vitals.patient_id, Vitals.recorded_at.desc()))
    rows = (await db.execute(q)).all()
    return sorted(rows, key=lambda r: (-(r[0].news2_score if r[0].news2_score is not None else -1), r[1]))
