"""Builds the printable lab report PDF for an order. Shared by the report endpoint and the patient data export."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lab import LabOrder
from app.models.org import Organization
from app.models.patient import Patient
from app.services import lab_service, patient_service, report_pdf
from app.services.storage import load_decrypted


async def render(db: AsyncSession, o: LabOrder, p: Patient, name: str, draft: bool = False) -> bytes | None:
    rows = await lab_service.results_for(db, o.id)
    if not rows:
        return None
    org = (await db.execute(select(Organization).where(Organization.id == o.organization_id))).scalar_one()
    sig = None
    if org.signature_path:
        try:
            sig = load_decrypted(org.signature_path)
        except FileNotFoundError:
            sig = None
    age, sex = patient_service.age_years(p), patient_service.sex_code(p.gender)
    approved_by = (o.explanation or {}).get("approved_by")
    return report_pdf.build_report_pdf(
        org={"name": org.name, "address": org.address, "phone": org.phone, "email": org.email, "accreditation": org.accreditation,
             "report_footer": org.report_footer, "signatory_name": org.signatory_name, "signatory_title": org.signatory_title},
        patient={"name": name, "age_sex": f"{int(age) if age is not None else '-'} y / {'Male' if sex == 'M' else 'Female' if sex == 'F' else '-'}", "code": str(p.id)[:8].upper()},
        order={"id": o.id, "accession_no": o.accession_no, "version": o.version, "amend_reason": o.amend_reason,
               "collected": o.collected_at.strftime("%d %b %Y %H:%M") if o.collected_at else "-",
               "reported": o.released_at.strftime("%d %b %Y %H:%M") if o.released_at else "draft", "referring_doctor": o.referring_doctor},
        results=[{"name": r.name, "value": float(r.value), "unit": r.unit, "ref_text": r.ref_text, "flag": r.flag} for r in rows],
        calculated=lab_service.calculated_for(rows, p), explanation=o.explanation, approved_by=approved_by,
        signature_png=sig, draft=draft or o.status != "released")
