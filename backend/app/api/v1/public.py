"""Public, unauthenticated: confirm that a printed report is genuine. Reveals no results and no full name."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import rate_limit
from app.db.session import get_db
from app.models.lab import LabOrder
from app.models.org import Organization
from app.models.patient import Patient
from app.models.user import User
from app.services.report_pdf import verify_code

router = APIRouter(prefix="/public", tags=["public"])


@router.get("/verify/{order_id}/{code}", dependencies=[Depends(rate_limit("verify", 30, 60))])
async def verify_report(order_id: uuid.UUID, code: str, db: AsyncSession = Depends(get_db)):
    o = (await db.execute(select(LabOrder).where(LabOrder.id == order_id))).scalar_one_or_none()
    if o is None:
        raise HTTPException(404, "No such report.")
    # which version was printed? compare against the current and every earlier version
    printed = next((v for v in range(1, o.version + 1) if verify_code(o.id, v) == code), None)
    if printed is None:
        raise HTTPException(404, "This code does not match any report. The printout may be forged.")
    org = (await db.execute(select(Organization).where(Organization.id == o.organization_id))).scalar_one()
    p = (await db.execute(select(Patient).where(Patient.id == o.patient_id))).scalar_one()
    name = (await db.execute(select(User.full_name).where(User.id == p.user_id))).scalar_one()
    initials = " ".join(f"{w[0].upper()}." for w in name.split()[:3])
    if o.status != "released":
        state = "under_correction"
    elif printed == o.version:
        state = "current"
    else:
        state = "superseded"
    return {"authentic": True, "state": state, "lab": org.name, "accession_no": o.accession_no, "printed_version": printed, "latest_version": o.version,
            "released_at": o.released_at.isoformat() if o.released_at else None, "patient_initials": initials,
            "message": {"current": "This is the current, approved version of the report.",
                        "superseded": "This printout was corrected later. Ask the lab for the latest version.",
                        "under_correction": "This report is being corrected. Do not rely on this printout until the lab re-issues it."}[state]}
