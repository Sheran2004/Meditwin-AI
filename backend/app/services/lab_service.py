"""Blood-test workflow logic: orders -> results (manual or AI-extracted) -> human verification -> release."""
import uuid
from datetime import datetime, timezone

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lab import LabOrder, LabResult
from app.models.org import AccessionCounter, Organization
from app.models.patient import Patient
from app.models.user import User
from app.rules import lab_engine
from app.services import catalog
from app.services.patient_service import age_years, sex_code


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def next_accession(db: AsyncSession, org_id) -> str:
    """PREFIX-YYMMDD-NNNN, numbered per lab per day. The counter row is updated atomically, so two orders never share a number."""
    prefix = (await db.execute(select(Organization.accession_prefix).where(Organization.id == org_id))).scalar_one_or_none() or "LAB"
    today = date.today()
    stmt = pg_insert(AccessionCounter).values(organization_id=org_id, day=today, seq=1)
    stmt = stmt.on_conflict_do_update(index_elements=["organization_id", "day"], set_={"seq": AccessionCounter.seq + 1}).returning(AccessionCounter.seq)
    seq = (await db.execute(stmt)).scalar_one()
    return f"{prefix}-{today.strftime('%y%m%d')}-{seq:04d}"


def _norm_name(s: str) -> str:
    return " ".join((s or "").lower().split())


def check_identity(patient: Patient, patient_name: str, confirm_name: str, confirm_dob, skip_reason: str | None) -> dict:
    """Two-identifier check at the bedside: the person collecting reads out name AND date of birth. Returns the record to store."""
    name_ok = _norm_name(confirm_name) == _norm_name(patient_name)
    if patient.date_of_birth is not None:
        dob_ok = confirm_dob == patient.date_of_birth
        second = "dob"
    else:
        dob_ok = bool(skip_reason and len(skip_reason.strip()) >= 5)
        second = "skipped"
    return {"name_ok": name_ok, "second_identifier": second, "second_ok": dob_ok, "skip_reason": (skip_reason or None) if second == "skipped" else None}


async def create_order(db: AsyncSession, patient_id: uuid.UUID, panels: list[str], priority: str, by: User, referring_doctor: str | None = None) -> LabOrder:
    cat = await catalog.load_catalogue(db, by.organization_id)
    unknown = [p for p in panels if p not in cat.panels]
    if unknown:
        raise ValueError(f"Unknown panel(s): {', '.join(unknown)}")
    order = LabOrder(patient_id=patient_id, organization_id=by.organization_id, ordered_by=by.id, panels=sorted(set(panels)), priority=priority, referring_doctor=referring_doctor,
                     accession_no=await next_accession(db, by.organization_id))
    db.add(order)
    await db.commit()
    await db.refresh(order)
    return order


async def _previous(db: AsyncSession, patient_id, code: str, exclude_order_id) -> dict | None:
    r = await db.execute(select(LabResult).where(LabResult.patient_id == patient_id, LabResult.code == code,
                                                 LabResult.order_id != exclude_order_id).order_by(LabResult.created_at.desc()).limit(1))
    row = r.scalar_one_or_none()
    return {"value": float(row.value), "at": row.created_at} if row else None


def _apply(row: LabResult, ev: dict) -> None:
    row.name, row.value, row.unit = ev["name"], ev["value"], ev["unit"]
    row.reported_value, row.reported_unit = ev["reported_value"], ev["reported_unit"]
    row.low, row.high, row.ref_text = ev["low"], ev["high"], ev["ref_text"]
    row.flag, row.severity, row.interpretation = ev["flag"], ev["severity"], ev["interpretation"]
    row.notes, row.delta = ev["notes"], ev["delta"]


async def upsert_results(db: AsyncSession, order: LabOrder, patient: Patient, entries: list[dict], source: str, by: User) -> list[LabResult]:
    if order.status == "released":
        raise PermissionError("This order is already released and can no longer be changed.")
    if order.sample_verified_at is None:
        raise PermissionError("Scan the sample barcode (accession number) first, so results cannot be entered against the wrong sample.")
    sex = sex_code(patient.gender)
    cat = await catalog.load_catalogue(db, order.organization_id)
    rows = []
    for e in entries:
        code = e["code"]
        if code not in cat.analytes:
            raise ValueError(f"Unknown test code: {code}")
        ev = lab_engine.evaluate(code, float(e["value"]), e.get("unit"), sex, await _previous(db, patient.id, code, order.id), analyte=cat.analytes[code])
        row = (await db.execute(select(LabResult).where(LabResult.order_id == order.id, LabResult.code == code))).scalar_one_or_none()
        if row is None:
            row = LabResult(order_id=order.id, patient_id=patient.id, code=code, source=source, name=ev["name"], value=0, unit="",
                            reported_value=0, reported_unit="")
        _apply(row, ev)
        row.source = source
        row.verified = source == "manual"
        row.verified_by = by.id if source == "manual" else None
        db.add(row)
        rows.append(row)
    await db.flush()
    order.status = "in_review"
    await _refresh_flags(db, order)
    await db.commit()
    for r in rows:
        await db.refresh(r)
    return rows


async def re_evaluate(db: AsyncSession, order: LabOrder, patient: Patient, row: LabResult, value: float | None, unit: str | None, by: User) -> None:
    cat = await catalog.load_catalogue(db, order.organization_id)
    ev = lab_engine.evaluate(row.code, float(value if value is not None else row.reported_value), unit or row.reported_unit,
                             sex_code(patient.gender), await _previous(db, patient.id, row.code, order.id), analyte=cat.analytes.get(row.code))
    _apply(row, ev)
    row.verified, row.verified_by = True, by.id
    await db.flush()
    await _refresh_flags(db, order)


async def _refresh_flags(db: AsyncSession, order: LabOrder) -> None:
    n = (await db.execute(select(func.count()).select_from(LabResult).where(LabResult.order_id == order.id, LabResult.severity == 2))).scalar_one()
    order.has_critical = n > 0


async def results_for(db: AsyncSession, order_id) -> list[LabResult]:
    r = await db.execute(select(LabResult).where(LabResult.order_id == order_id).order_by(LabResult.code))
    return list(r.scalars().all())


def calculated_for(rows: list[LabResult], patient: Patient) -> list[dict]:
    return lab_engine.calculated_values({r.code: float(r.value) for r in rows if r.severity != lab_engine.SEV_IMPLAUSIBLE},
                                        age_years(patient), sex_code(patient.gender))


def explanation_inputs(rows: list[LabResult], calc: list[dict]) -> list[dict]:
    items = [{"code": r.code, "name": r.name, "value": float(r.value), "unit": r.unit, "flag": r.flag, "ref_text": r.ref_text,
              "interpretation": r.interpretation} for r in rows]
    items += [{"code": c["code"], "name": c["name"], "value": c["value"], "unit": c["unit"], "flag": "calculated",
               "ref_text": "", "interpretation": c.get("interpretation")} for c in calc if c.get("interpretation")]
    return items


def default_summary(rows: list[LabResult], language: str) -> str:
    abn = [r for r in rows if r.severity >= 1]
    if language == "hi":
        if not abn:
            return "आपके सभी जाँचे गए मान सामान्य सीमा में हैं। कोई सवाल हो तो अपने डॉक्टर से पूछें।"
        return f"{len(abn)} जाँच सामान्य सीमा से बाहर है। कृपया परिणाम किसी डॉक्टर को दिखाकर सलाह लें।"
    if not abn:
        return "All of the tests below are within the usual reference range. If you have questions, please ask your physician."
    return f"{len(abn)} test(s) are outside the usual reference range. Please show these results to a physician for advice."
