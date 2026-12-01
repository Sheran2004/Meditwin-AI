"""Receives analyser messages, matches them to a lab order by the sample number, and files the numbers as UNVERIFIED results."""
import hashlib
import secrets
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.instruments import parsers
from app.models.instrument import Instrument, InstrumentCode, InstrumentMessage
from app.models.lab import LabOrder
from app.models.patient import Patient
from app.services import catalog, lab_service

MAX_MESSAGE = 200_000


def new_key() -> tuple[str, str, str]:
    raw = "mti_" + secrets.token_urlsafe(32)
    return raw, hash_key(raw), raw[:10]


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class _System:
    """The 'actor' for audit rows written when a machine, not a person, sends data."""
    def __init__(self, org_id):
        self.id, self.organization_id = None, org_id


async def code_map(db: AsyncSession, instrument_id) -> dict[str, InstrumentCode]:
    rows = (await db.execute(select(InstrumentCode).where(InstrumentCode.instrument_id == instrument_id))).scalars().all()
    return {r.instrument_code.strip().upper(): r for r in rows}


async def apply_to_order(db: AsyncSession, inst: Instrument, order: LabOrder, parsed: parsers.ParsedReport) -> tuple[list[str], list[dict]]:
    """Files the parsed numbers on the order through the same rules engine as manual entry. They are stored as analyser results, not verified."""
    patient = (await db.execute(select(Patient).where(Patient.id == order.patient_id))).scalar_one()
    cat = await catalog.load_catalogue(db, order.organization_id)
    cmap = await code_map(db, inst.id)
    entries, applied, unmapped = {}, [], []
    for r in parsed.results:
        mapped = cmap.get(r.code.strip().upper())
        analyte = mapped.analyte_code if mapped else (cat.resolve(r.code) or cat.resolve(r.name))
        if analyte is None or analyte not in cat.analytes:
            unmapped.append({"code": r.code, "name": r.name, "value": r.value, "unit": r.unit})
            continue
        entries[analyte] = {"code": analyte, "value": r.value, "unit": r.unit or (mapped.unit if mapped else None)}      # a later value for the same test is a correction
    if entries:
        await lab_service.upsert_results(db, order, patient, list(entries.values()), "analyser", None)
        applied = list(entries)
    return applied, unmapped


async def ingest(db: AsyncSession, inst: Instrument, raw: str) -> InstrumentMessage:
    raw = raw.strip()
    digest = hashlib.sha256(raw.encode()).hexdigest()
    same = (await db.execute(select(InstrumentMessage).where(InstrumentMessage.instrument_id == inst.id, InstrumentMessage.raw_hash == digest))).scalar_one_or_none()
    if same is not None:
        same.detail = {**(same.detail or {}), "duplicate_received": True}
        return same
    parsed = parsers.parse(inst.protocol, raw)
    msg = InstrumentMessage(organization_id=inst.organization_id, instrument_id=inst.id, protocol=inst.protocol, raw=parsers.redact(inst.protocol, raw)[:MAX_MESSAGE],
                            raw_hash=digest, accession_no=parsed.accession_no, status="error", detail={"skipped": parsed.skipped})
    if parsed.errors or not parsed.accession_no:
        msg.error = "; ".join(parsed.errors) or "No sample number found in the message."
    elif not parsed.results:
        msg.status, msg.error = "held", "The message contained no usable numeric results."
    else:
        order = (await db.execute(select(LabOrder).where(LabOrder.organization_id == inst.organization_id,
                                                         func.upper(LabOrder.accession_no) == parsed.accession_no.upper()).with_for_update())).scalar_one_or_none()
        if order is None:
            msg.status, msg.error = "unmatched", f"No order has sample number {parsed.accession_no}."
        else:
            msg.order_id = order.id
            if order.status == "released":
                msg.status, msg.error = "held", "That report is already released. Amend it first if the analyser result should replace it."
            elif order.sample_verified_at is None:
                msg.status, msg.error = "held", "The tube barcode has not been scanned at the bench yet, so the sample is not confirmed. Scan it, then attach this message."
            else:
                applied, unmapped = await apply_to_order(db, inst, order, parsed)
                msg.detail = {"applied": applied, "unmapped": unmapped, "skipped": parsed.skipped}
                msg.status = "applied" if applied else "held"
                if not applied:
                    msg.error = "None of the test codes could be matched to your tests. Add them to this analyser's code map."
    db.add(msg)
    inst.last_seen_at = _now()
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise
    return msg
