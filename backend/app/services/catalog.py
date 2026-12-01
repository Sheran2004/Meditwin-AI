"""
The test catalogue as one lab sees it: the built-in defaults, with that lab's edited ranges and its own extra tests applied.
Results store the range they were judged against, so editing a range never rewrites a result that was already released.
"""
import copy
from dataclasses import dataclass, field, replace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.org import AnalyteOverride
from app.rules.reference_ranges import ANALYTES, BY_CODE, PANELS, Analyte, build_alias_index, resolve_in


@dataclass
class Catalogue:
    analytes: dict[str, Analyte]
    panels: dict[str, dict]
    alias_index: dict[str, str]
    confirmed: set[str] = field(default_factory=set)
    sources: dict[str, str] = field(default_factory=dict)       # code -> default | edited | custom
    updated: dict[str, str] = field(default_factory=dict)

    def resolve(self, name: str) -> str | None:
        return resolve_in(self.alias_index, name)


def _tup(r):
    return None if r is None else (r[0], r[1])


def ranges_from_json(raw: dict) -> dict:
    return {k: _tup(v) for k, v in raw.items() if v is not None}


def ranges_to_json(ranges: dict) -> dict:
    return {k: [v[0], v[1]] for k, v in ranges.items()}


def apply_override(base: Analyte, data: dict) -> Analyte:
    kw = {}
    if "ranges" in data:
        kw["ranges"] = ranges_from_json(data["ranges"])
    for k in ("crit_low", "crit_high", "delta_pct", "plaus_min", "plaus_max"):
        if k in data:
            kw[k] = data[k] if data[k] is not None or k.startswith("crit") else getattr(base, k)
    return replace(base, **kw) if kw else base


def custom_analyte(code: str, data: dict) -> Analyte:
    return Analyte(code=code, name=data["name"], unit=data["unit"], panel=data["panel"], ranges=ranges_from_json(data["ranges"]),
                   crit_low=data.get("crit_low"), crit_high=data.get("crit_high"), plaus_min=data.get("plaus_min", 0.0),
                   plaus_max=data.get("plaus_max", 1e9), delta_pct=data.get("delta_pct", 50.0), aliases=tuple(data.get("aliases", [])),
                   same_units=(data["unit"].lower(),))


def analyte_to_json(a: Analyte) -> dict:
    return {"name": a.name, "unit": a.unit, "panel": a.panel, "ranges": ranges_to_json(a.ranges), "crit_low": a.crit_low, "crit_high": a.crit_high,
            "delta_pct": a.delta_pct, "plaus_min": a.plaus_min, "plaus_max": a.plaus_max}


async def load_catalogue(db: AsyncSession, org_id) -> Catalogue:
    analytes = dict(BY_CODE)
    panels = copy.deepcopy(PANELS)
    sources = {c: "default" for c in analytes}
    confirmed: set[str] = set()
    updated: dict[str, str] = {}
    rows = (await db.execute(select(AnalyteOverride).where(AnalyteOverride.organization_id == org_id))).scalars().all()
    for r in rows:
        if r.confirmed_at:
            confirmed.add(r.code)
        if r.updated_at:
            updated[r.code] = r.updated_at.isoformat()
        if r.kind == "override" and r.code in analytes:
            if r.data:
                analytes[r.code] = apply_override(analytes[r.code], r.data)
                sources[r.code] = "edited"
        elif r.kind == "custom" and r.data.get("active", True):
            a = custom_analyte(r.code, r.data)
            analytes[r.code] = a
            sources[r.code] = "custom"
            confirmed.add(r.code)                         # the lab defined it itself
            panels.setdefault(a.panel, {"name": r.data.get("panel_name") or a.panel, "codes": []})["codes"].append(r.code)
    return Catalogue(analytes=analytes, panels=panels, alias_index=build_alias_index(analytes.values()), confirmed=confirmed, sources=sources, updated=updated)
