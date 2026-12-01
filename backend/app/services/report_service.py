"""
Patient's own "outside report" analyser (a lab report from another lab).
Pipeline: validate bytes -> encrypt + store -> OCR -> scrub PII -> LLM extracts numbers -> RULES flag them ->
LLM explains the flagged ones -> saved. OCR text is NOT stored (data minimisation).
"""
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import groq_client
from app.ai.ocr import extract_text_from_image, extract_text_from_pdf
from app.models.patient import Patient
from app.models.report import Report
from app.privacy import scrub_text
from app.rules import lab_engine
from app.services.patient_service import age_years, sex_code
from app.services.storage import save_encrypted


def analyse_bytes(data: bytes, kind: str, patient: Patient, patient_name: str, language: str, cat) -> dict:
    """Blocking (OCR + network) — call from a thread."""
    text = extract_text_from_pdf(data) if kind == "pdf" else extract_text_from_image(data)
    if len(text.strip()) < 20:
        return {"summary": "No readable text could be extracted from this file.", "results": [], "items": [], "when_to_seek_care": "", "unmapped": []}
    extracted = groq_client.extract_lab_values(scrub_text(text, [patient_name]))
    sex, results, unmapped, seen = sex_code(patient.gender), [], [], set()
    for r in extracted:
        code = cat.resolve(r["name"])
        if code is None:
            unmapped.append(r["name"])
        elif code not in seen:
            seen.add(code)
            results.append(lab_engine.evaluate(code, r["value"], r["unit"], sex, analyte=cat.analytes[code]))
    calc = lab_engine.calculated_values({r["code"]: r["value"] for r in results if r["severity"] != 3}, age_years(patient), sex)
    inputs = [{k: r[k] for k in ("code", "name", "value", "unit", "flag", "ref_text", "interpretation")} for r in results]
    inputs += [{"code": c["code"], "name": c["name"], "value": c["value"], "unit": c["unit"], "flag": "calculated", "ref_text": "",
                "interpretation": c.get("interpretation")} for c in calc if c.get("interpretation")]
    draft = groq_client.draft_lab_explanation(inputs, language, age_years(patient), sex) if inputs else {"summary": "No known tests were recognised in this report.", "items": [], "when_to_seek_care": ""}
    return {**draft, "results": results, "calculated": calc, "unmapped": unmapped}


async def store_report(db: AsyncSession, patient: Patient, data: bytes, kind: str, analysis: dict, language: str) -> Report:
    by_code = {i["code"]: i["text"] for i in analysis.get("items", [])}
    abnormal = [{"name": r["name"], "value": f'{r["value"]} {r["unit"]}', "normal_range": r["ref_text"],
                 "explanation": by_code.get(r["code"]) or (r["interpretation"] or r["flag"].replace("_", " "))}
                for r in analysis.get("results", []) if r["severity"] >= 1]
    rep = Report(id=uuid.uuid4(), patient_id=patient.id, file_url=save_encrypted("reports", data), ocr_text=None,
                 ai_summary={"summary": analysis.get("summary", ""), "when_to_seek_care": analysis.get("when_to_seek_care", ""),
                             "results": analysis.get("results", []), "calculated": analysis.get("calculated", []),
                             "unmapped": analysis.get("unmapped", []), "kind": kind,
                             "note": "AI-assisted explanation. Flags come from reference-range rules. Not a diagnosis."},
                 abnormal_values={"items": abnormal}, language=language)
    db.add(rep)
    await db.commit()
    await db.refresh(rep)
    return rep


async def list_reports(db: AsyncSession, patient_id: uuid.UUID) -> list[Report]:
    r = await db.execute(select(Report).where(Report.patient_id == patient_id, Report.deleted_at.is_(None)).order_by(Report.uploaded_at.desc()))
    return list(r.scalars().all())
