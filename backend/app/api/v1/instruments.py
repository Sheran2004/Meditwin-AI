"""
Analyser interface. Machines send results with an instrument API key (through the small bridge program in the lab);
people manage the instruments, code maps and the inbox of messages that need a human.
Nothing here decides normal or abnormal and nothing is released: results land UNVERIFIED and a technician must verify them.
"""
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import roles
from app.core.deps import require_roles
from app.core.rate_limit import rate_limit
from app.db.session import get_db
from app.instruments import parsers
from app.models.instrument import Instrument, InstrumentCode, InstrumentMessage
from app.models.lab import LabOrder
from app.models.org import Organization
from app.models.user import User, UserRole
from app.schemas.common import CleanLine
from app.services import catalog, instrument_service as svc
from app.services.audit import audit

router = APIRouter(tags=["analysers"])
ADMIN = Depends(require_roles(UserRole.ADMIN))
LAB = Depends(require_roles(*roles.LAB))


# ---------------- machine side: authenticated by the instrument key ----------------

async def instrument_auth(x_instrument_key: str = Header(default="", max_length=100), db: AsyncSession = Depends(get_db)) -> Instrument:
    bad = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid instrument key.")
    if not x_instrument_key.startswith("mti_"):
        raise bad
    inst = (await db.execute(select(Instrument).where(Instrument.api_key_hash == svc.hash_key(x_instrument_key)))).scalar_one_or_none()
    if inst is None or not inst.active:
        raise bad
    org_active = (await db.execute(select(Organization.is_active).where(Organization.id == inst.organization_id))).scalar_one()
    if not org_active:
        raise bad
    return inst


class Ingest(BaseModel):
    message: str = Field(min_length=10, max_length=svc.MAX_MESSAGE)


@router.get("/instruments/ping", dependencies=[Depends(rate_limit("ipping", 120, 60))])
async def ping(inst: Instrument = Depends(instrument_auth), db: AsyncSession = Depends(get_db)) -> dict:
    inst.last_seen_at = svc._now()
    await db.commit()
    return {"ok": True, "instrument": inst.name, "protocol": inst.protocol}


@router.post("/instruments/ingest", dependencies=[Depends(rate_limit("ingest", 600, 60))])
async def ingest(payload: Ingest, inst: Instrument = Depends(instrument_auth), db: AsyncSession = Depends(get_db)) -> dict:
    """A 200 means the message was received and filed (even if it needs a person); the bridge then stops retrying it."""
    msg = await svc.ingest(db, inst, payload.message)
    audit(db, svc._System(inst.organization_id), "instrument.ingest", "instrument_messages", f"{msg.id} {msg.status}")
    await db.commit()
    d = msg.detail or {}
    return {"status": msg.status, "message_id": str(msg.id), "accession_no": msg.accession_no, "applied": d.get("applied", []), "unmapped": len(d.get("unmapped", [])),
            "duplicate": bool(d.get("duplicate_received")), "error": msg.error}


# ---------------- administrators: instruments and code maps ----------------

class InstrumentCreate(BaseModel):
    name: CleanLine = Field(min_length=2)
    vendor_model: CleanLine | None = None
    protocol: str = Field(pattern="^(hl7|astm)$")


class InstrumentPatch(BaseModel):
    name: CleanLine | None = Field(default=None, min_length=2)
    active: bool | None = None


class CodeRow(BaseModel):
    instrument_code: CleanLine = Field(min_length=1)
    analyte_code: str = Field(min_length=1, max_length=20)
    unit: CleanLine | None = None


def _inst_out(i: Instrument, n_codes: int = 0) -> dict:
    return {"id": str(i.id), "name": i.name, "vendor_model": i.vendor_model, "protocol": i.protocol, "active": i.active, "key_prefix": i.key_prefix,
            "last_seen_at": i.last_seen_at.isoformat() if i.last_seen_at else None, "codes": n_codes}


async def _mine(db: AsyncSession, inst_id: uuid.UUID, admin: User) -> Instrument:
    i = (await db.execute(select(Instrument).where(Instrument.id == inst_id, Instrument.organization_id == admin.organization_id))).scalar_one_or_none()
    if i is None:
        raise HTTPException(404, "Instrument not found.")
    return i


@router.get("/admin/instruments")
async def list_instruments(admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    counts = dict((await db.execute(select(InstrumentCode.instrument_id, func.count()).group_by(InstrumentCode.instrument_id))).all())
    rows = (await db.execute(select(Instrument).where(Instrument.organization_id == admin.organization_id).order_by(Instrument.created_at))).scalars().all()
    return [_inst_out(i, counts.get(i.id, 0)) for i in rows]


@router.post("/admin/instruments", status_code=status.HTTP_201_CREATED)
async def create_instrument(payload: InstrumentCreate, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    raw, digest, prefix = svc.new_key()
    inst = Instrument(organization_id=admin.organization_id, name=payload.name, vendor_model=payload.vendor_model, protocol=payload.protocol,
                      api_key_hash=digest, key_prefix=prefix, created_by=admin.id)
    db.add(inst)
    await db.flush()
    audit(db, admin, "instrument.create", "instruments", inst.id)
    await db.commit()
    return {"instrument": _inst_out(inst), "api_key": raw, "note": "Copy this key into the bridge now. It is shown once and cannot be read back."}


@router.patch("/admin/instruments/{inst_id}")
async def patch_instrument(inst_id: uuid.UUID, payload: InstrumentPatch, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    inst = await _mine(db, inst_id, admin)
    if payload.name is not None:
        inst.name = payload.name
    if payload.active is not None:
        inst.active = payload.active
    audit(db, admin, "instrument.update", "instruments", inst.id)
    await db.commit()
    return _inst_out(inst)


@router.post("/admin/instruments/{inst_id}/rotate-key")
async def rotate_key(inst_id: uuid.UUID, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    inst = await _mine(db, inst_id, admin)
    raw, digest, prefix = svc.new_key()
    inst.api_key_hash, inst.key_prefix = digest, prefix
    audit(db, admin, "instrument.rotate_key", "instruments", inst.id)
    await db.commit()
    return {"instrument": _inst_out(inst), "api_key": raw, "note": "The old key stopped working. Put this one in the bridge."}


@router.get("/admin/instruments/{inst_id}/codes")
async def get_codes(inst_id: uuid.UUID, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    inst = await _mine(db, inst_id, admin)
    return [{"instrument_code": c.instrument_code, "analyte_code": c.analyte_code, "unit": c.unit} for c in (await svc.code_map(db, inst.id)).values()]


@router.put("/admin/instruments/{inst_id}/codes")
async def put_codes(inst_id: uuid.UUID, rows: list[CodeRow], admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    """Replaces the analyser's code map. Its own code (for example 'WBC' or '718-7') points at one of the lab's tests."""
    inst = await _mine(db, inst_id, admin)
    if len(rows) > 400:
        raise HTTPException(422, "Too many rows.")
    cat = await catalog.load_catalogue(db, admin.organization_id)
    seen = set()
    for r in rows:
        if r.analyte_code not in cat.analytes:
            raise HTTPException(422, f"Unknown test: {r.analyte_code}")
        key = r.instrument_code.strip().upper()
        if key in seen:
            raise HTTPException(422, f"The code {r.instrument_code} appears twice.")
        seen.add(key)
    await db.execute(delete(InstrumentCode).where(InstrumentCode.instrument_id == inst.id))
    for r in rows:
        db.add(InstrumentCode(instrument_id=inst.id, instrument_code=r.instrument_code.strip(), analyte_code=r.analyte_code, unit=r.unit))
    audit(db, admin, "instrument.set_codes", "instruments", inst.id)
    await db.commit()
    return {"saved": len(rows)}


# ---------------- lab: the inbox of messages that need a person ----------------

class Attach(BaseModel):
    order_id: uuid.UUID
    confirm_mismatch: bool = False


class Dismiss(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


def _msg_out(m: InstrumentMessage, inst_name: str, with_raw: bool = False) -> dict:
    d = m.detail or {}
    out = {"id": str(m.id), "instrument": inst_name, "status": m.status, "accession_no": m.accession_no, "order_id": str(m.order_id) if m.order_id else None, "error": m.error,
           "applied": d.get("applied", []), "unmapped": d.get("unmapped", []), "skipped": d.get("skipped", []), "received_at": m.received_at.isoformat()}
    if with_raw:
        out["raw"] = m.raw
    return out


@router.get("/lab/analyser-inbox")
async def inbox(state: str | None = None, limit: int = 100, user: User = LAB, db: AsyncSession = Depends(get_db)):
    q = (select(InstrumentMessage, Instrument.name).join(Instrument, Instrument.id == InstrumentMessage.instrument_id)
         .where(InstrumentMessage.organization_id == user.organization_id).order_by(InstrumentMessage.received_at.desc()).limit(min(limit, 200)))
    if state:
        q = q.where(InstrumentMessage.status == state)
    return [_msg_out(m, n) for m, n in (await db.execute(q)).all()]


async def _msg(db: AsyncSession, mid: uuid.UUID, user: User) -> tuple[InstrumentMessage, Instrument]:
    row = (await db.execute(select(InstrumentMessage, Instrument).join(Instrument, Instrument.id == InstrumentMessage.instrument_id)
                            .where(InstrumentMessage.id == mid, InstrumentMessage.organization_id == user.organization_id))).first()
    if row is None:
        raise HTTPException(404, "Message not found.")
    return row


@router.get("/lab/analyser-inbox/{mid}")
async def inbox_one(mid: uuid.UUID, user: User = LAB, db: AsyncSession = Depends(get_db)):
    m, inst = await _msg(db, mid, user)
    return _msg_out(m, inst.name, with_raw=True)


@router.post("/lab/analyser-inbox/{mid}/attach")
async def attach(mid: uuid.UUID, payload: Attach, user: User = LAB, db: AsyncSession = Depends(get_db)):
    """A person files a held or unmatched message on an order. The sample must be confirmed at the bench, and using an order whose sample
    number differs from the message needs an explicit confirmation. Both are audited."""
    m, inst = await _msg(db, mid, user)
    if m.status not in ("held", "unmatched", "error"):
        raise HTTPException(409, "This message was already dealt with.")
    order = (await db.execute(select(LabOrder).where(LabOrder.id == payload.order_id, LabOrder.organization_id == user.organization_id).with_for_update())).scalar_one_or_none()
    if order is None:
        raise HTTPException(404, "Order not found.")
    if order.status == "released":
        raise HTTPException(409, "That report is already released. Amend it first.")
    if order.sample_verified_at is None:
        raise HTTPException(409, "Scan the tube barcode for that order first.")
    parsed = parsers.parse(inst.protocol, m.raw)
    if not parsed.results:
        raise HTTPException(422, "This message holds no usable results.")
    if (parsed.accession_no or "").upper() != order.accession_no.upper() and not payload.confirm_mismatch:
        raise HTTPException(409, f"The message is for sample {parsed.accession_no}, but this order is {order.accession_no}. Confirm only if you are sure it is the same sample.")
    applied, unmapped = await svc.apply_to_order(db, inst, order, parsed)
    if not applied:
        raise HTTPException(422, "None of the test codes could be matched. Add them to the analyser's code map first.")
    m.order_id, m.status, m.error = order.id, "applied", None
    m.detail = {"applied": applied, "unmapped": unmapped, "skipped": parsed.skipped, "attached_by": str(user.id)}
    audit(db, user, "lab.analyser_attach", "instrument_messages", f"{m.id} -> {order.accession_no}" + (" MISMATCH CONFIRMED" if (parsed.accession_no or "").upper() != order.accession_no.upper() else ""))
    await db.commit()
    return _msg_out(m, inst.name)


@router.post("/lab/analyser-inbox/{mid}/dismiss")
async def dismiss(mid: uuid.UUID, payload: Dismiss, user: User = LAB, db: AsyncSession = Depends(get_db)):
    m, inst = await _msg(db, mid, user)
    if m.status == "applied":
        raise HTTPException(409, "This message was already applied.")
    m.status, m.error = "dismissed", payload.reason
    audit(db, user, "lab.analyser_dismiss", "instrument_messages", m.id)
    await db.commit()
    return _msg_out(m, inst.name)
