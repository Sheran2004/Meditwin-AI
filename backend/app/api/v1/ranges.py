"""Admin: the lab's own reference ranges, critical limits and extra tests, with a full change history."""
import re

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_roles
from app.db.session import get_db
from app.models.lab import LabResult
from app.models.org import AnalyteHistory, AnalyteOverride
from app.models.user import User, UserRole
from app.rules.reference_ranges import BY_CODE
from app.services import catalog
from app.services.audit import audit
from app.services.lab_service import _now

router = APIRouter(prefix="/admin", tags=["reference ranges"])
ADMIN = Depends(require_roles(UserRole.ADMIN))
Pair = tuple[float | None, float | None]


class RangeBody(BaseModel):
    ranges: dict[str, Pair]                                    # {"ANY": [lo, hi]} or {"M": [...], "F": [...]}
    crit_low: float | None = None
    crit_high: float | None = None
    delta_pct: float | None = Field(default=None, gt=0, le=1000)
    reason: str = Field(min_length=5, max_length=300)

    @model_validator(mode="after")
    def _check(self):
        if not self.ranges or not set(self.ranges) <= {"ANY", "M", "F"} or ("ANY" in self.ranges and len(self.ranges) > 1):
            raise ValueError('ranges must be {"ANY": [low, high]} or {"M": [...], "F": [...]}')
        for lo, hi in self.ranges.values():
            if lo is None and hi is None:
                raise ValueError("A range needs a low or a high value.")
            if lo is not None and hi is not None and lo >= hi:
                raise ValueError("The low value must be smaller than the high value.")
        lows = [lo for lo, _ in self.ranges.values() if lo is not None]
        highs = [hi for _, hi in self.ranges.values() if hi is not None]
        if self.crit_low is not None and lows and self.crit_low >= min(lows):
            raise ValueError("The critical low limit must be below the normal range.")
        if self.crit_high is not None and highs and self.crit_high <= max(highs):
            raise ValueError("The critical high limit must be above the normal range.")
        return self


class CustomTest(RangeBody):
    code: str = Field(min_length=2, max_length=12, pattern=r"^[A-Z][A-Z0-9_]*$")
    name: str = Field(min_length=2, max_length=80)
    unit: str = Field(min_length=1, max_length=30)
    panel: str = Field(min_length=2, max_length=12, pattern=r"^[A-Z][A-Z0-9_]*$")
    panel_name: str | None = Field(default=None, max_length=80)
    aliases: list[str] = Field(default_factory=list, max_length=10)
    plaus_min: float = 0.0
    plaus_max: float = 1e9


class Reason(BaseModel):
    reason: str = Field(min_length=5, max_length=300)


def _row(code: str, a, cat: catalog.Catalogue) -> dict:
    return {"code": code, "name": a.name, "unit": a.unit, "panel": a.panel, "ranges": catalog.ranges_to_json(a.ranges), "crit_low": a.crit_low, "crit_high": a.crit_high,
            "delta_pct": a.delta_pct, "source": cat.sources.get(code, "default"), "confirmed": code in cat.confirmed, "updated_at": cat.updated.get(code),
            "default_ranges": catalog.ranges_to_json(BY_CODE[code].ranges) if code in BY_CODE else None}


async def _override(db: AsyncSession, org_id, code: str) -> AnalyteOverride | None:
    return (await db.execute(select(AnalyteOverride).where(AnalyteOverride.organization_id == org_id, AnalyteOverride.code == code))).scalar_one_or_none()


@router.get("/ranges")
async def list_ranges(admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    cat = await catalog.load_catalogue(db, admin.organization_id)
    rows = [_row(c, a, cat) for c, a in cat.analytes.items()]
    return {"tests": sorted(rows, key=lambda r: (r["panel"], r["name"])), "unconfirmed": sum(1 for r in rows if not r["confirmed"]), "total": len(rows)}


@router.put("/ranges/{code}")
async def edit_range(code: str, body: RangeBody, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    cat = await catalog.load_catalogue(db, admin.organization_id)
    if code not in cat.analytes:
        raise HTTPException(404, "Unknown test.")
    old = catalog.analyte_to_json(cat.analytes[code])
    ov = await _override(db, admin.organization_id, code)
    patch = {"ranges": {k: list(v) for k, v in body.ranges.items()}, "crit_low": body.crit_low, "crit_high": body.crit_high}
    if body.delta_pct is not None:
        patch["delta_pct"] = body.delta_pct
    if ov is None:
        ov = AnalyteOverride(organization_id=admin.organization_id, code=code, kind="override", data=patch)
        db.add(ov)
    elif ov.kind == "custom":
        ov.data = {**ov.data, **patch}
    else:
        ov.data = {**ov.data, **patch}
    ov.updated_by, ov.updated_at, ov.confirmed_at, ov.confirmed_by = admin.id, _now(), _now(), admin.id       # editing it yourself counts as reviewing it
    await db.flush()
    cat2 = await catalog.load_catalogue(db, admin.organization_id)
    db.add(AnalyteHistory(organization_id=admin.organization_id, code=code, old=old, new=catalog.analyte_to_json(cat2.analytes[code]), reason=body.reason, changed_by=admin.id))
    audit(db, admin, "ranges.edit", "analytes", code)
    await db.commit()
    return _row(code, cat2.analytes[code], cat2)


@router.post("/ranges/{code}/reset")
async def reset_range(code: str, body: Reason, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    ov = await _override(db, admin.organization_id, code)
    if ov is None or ov.kind != "override" or not ov.data or code not in BY_CODE:
        raise HTTPException(409, "Nothing to reset: this test already uses the built-in defaults.")
    cat = await catalog.load_catalogue(db, admin.organization_id)
    db.add(AnalyteHistory(organization_id=admin.organization_id, code=code, old=catalog.analyte_to_json(cat.analytes[code]), new=catalog.analyte_to_json(BY_CODE[code]),
                          reason=body.reason, changed_by=admin.id))
    ov.data, ov.confirmed_at, ov.confirmed_by, ov.updated_at, ov.updated_by = {}, None, None, _now(), admin.id
    audit(db, admin, "ranges.reset", "analytes", code)
    await db.commit()
    cat2 = await catalog.load_catalogue(db, admin.organization_id)
    return _row(code, cat2.analytes[code], cat2)


@router.post("/ranges/{code}/confirm")
async def confirm_range(code: str, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    """The lab in-charge states that this test's ranges have been reviewed and are correct for this lab."""
    cat = await catalog.load_catalogue(db, admin.organization_id)
    if code not in cat.analytes:
        raise HTTPException(404, "Unknown test.")
    ov = await _override(db, admin.organization_id, code)
    if ov is None:
        ov = AnalyteOverride(organization_id=admin.organization_id, code=code, kind="override", data={})
        db.add(ov)
    ov.confirmed_at, ov.confirmed_by = _now(), admin.id
    audit(db, admin, "ranges.confirm", "analytes", code)
    await db.commit()
    cat2 = await catalog.load_catalogue(db, admin.organization_id)
    return _row(code, cat2.analytes[code], cat2)


@router.post("/ranges/confirm-all")
async def confirm_all(body: Reason, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    cat = await catalog.load_catalogue(db, admin.organization_id)
    n = 0
    for code in cat.analytes:
        if code in cat.confirmed:
            continue
        ov = await _override(db, admin.organization_id, code)
        if ov is None:
            ov = AnalyteOverride(organization_id=admin.organization_id, code=code, kind="override", data={})
            db.add(ov)
        ov.confirmed_at, ov.confirmed_by = _now(), admin.id
        n += 1
    audit(db, admin, "ranges.confirm_all", "analytes", f"{n} tests: {body.reason[:80]}")
    await db.commit()
    return {"confirmed": n}


@router.get("/ranges/{code}/history")
async def range_history(code: str, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(AnalyteHistory, User.full_name).join(User, User.id == AnalyteHistory.changed_by)
                             .where(AnalyteHistory.organization_id == admin.organization_id, AnalyteHistory.code == code)
                             .order_by(AnalyteHistory.changed_at.desc()))).all()
    return [{"at": h.changed_at.isoformat(), "by": by, "reason": h.reason, "old": h.old, "new": h.new} for h, by in rows]


@router.post("/tests", status_code=status.HTTP_201_CREATED)
async def add_custom_test(body: CustomTest, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    """A test the built-in list does not have. It then appears in orders, result entry and AI name matching."""
    cat = await catalog.load_catalogue(db, admin.organization_id)
    if body.code in cat.analytes or await _override(db, admin.organization_id, body.code) is not None:
        raise HTTPException(409, "That test code already exists or was used before. Choose a different code.")
    taken = [al for al in [body.name, *body.aliases] if cat.resolve(al)]
    if taken:
        raise HTTPException(409, f"Name already used by another test: {taken[0]}")
    data = {"name": body.name.strip(), "unit": body.unit.strip(), "panel": body.panel, "panel_name": body.panel_name, "aliases": [a.strip() for a in body.aliases if a.strip()],
            "ranges": {k: list(v) for k, v in body.ranges.items()}, "crit_low": body.crit_low, "crit_high": body.crit_high, "delta_pct": body.delta_pct or 50.0,
            "plaus_min": body.plaus_min, "plaus_max": body.plaus_max, "active": True}
    db.add(AnalyteOverride(organization_id=admin.organization_id, code=body.code, kind="custom", data=data, updated_by=admin.id, updated_at=_now(), confirmed_at=_now(), confirmed_by=admin.id))
    db.add(AnalyteHistory(organization_id=admin.organization_id, code=body.code, old=None, new=data, reason=body.reason, changed_by=admin.id))
    audit(db, admin, "ranges.add_test", "analytes", body.code)
    await db.commit()
    cat2 = await catalog.load_catalogue(db, admin.organization_id)
    return _row(body.code, cat2.analytes[body.code], cat2)


@router.delete("/tests/{code}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_custom_test(code: str, admin: User = ADMIN, db: AsyncSession = Depends(get_db)):
    ov = await _override(db, admin.organization_id, code)
    if ov is None or ov.kind != "custom":
        raise HTTPException(404, "Only tests your lab added can be removed.")
    used = (await db.execute(select(LabResult.id).where(LabResult.code == code).limit(1))).first()
    if used:
        ov.data = {**ov.data, "active": False}               # keep it for old results, stop offering it
    else:
        await db.delete(ov)
    audit(db, admin, "ranges.remove_test", "analytes", code)
    await db.commit()
