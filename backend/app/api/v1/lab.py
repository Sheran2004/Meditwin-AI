"""
Blood-test workflow routes.
Technician flow: order -> sample collected -> enter results (typed, or upload a report and let AI extract) ->
rules flag abnormal/critical values -> AI drafts a plain-language explanation -> technician verifies, edits and
RELEASES. The patient only ever sees released, human-approved results.
"""
import logging
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.ai import groq_client
from app.ai.ocr import extract_text_from_image, extract_text_from_pdf
from app.api.v1.patients import load_accessible
from app.core import roles
from app.core.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.lab import LabOrder, LabResult
from app.models.org import LabOrderRevision
from app.models.org import Organization
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.privacy import scrub_text
from app.rules.reference_ranges import BY_CODE
from app.schemas.lab import (AmendRequest, CollectRequest, ScanRequest, DraftRequest, LabOrderCreate, LabOrderOut, ReleaseRequest, ResultOut, ResultPatch, ResultsSubmit)
from app.services import alert_service, catalog, lab_report, lab_service, notify, patient_service
from app.services.audit import audit
from app.services.storage import detect_file_kind

logger = logging.getLogger(__name__)
router = APIRouter(tags=["lab"])
MAX_UPLOAD = 15 * 1024 * 1024
VIEW_RESULTS = (UserRole.ADMIN, UserRole.LAB_TECH, UserRole.NURSE)


async def _order(db: AsyncSession, order_id: uuid.UUID, user: User) -> LabOrder:
    o = (await db.execute(select(LabOrder).where(LabOrder.id == order_id, LabOrder.organization_id == user.organization_id))).scalar_one_or_none()
    if o is None:
        raise HTTPException(404, "Lab order not found")
    return o


async def _patient_of(db: AsyncSession, order: LabOrder) -> tuple[Patient, str]:
    p = (await db.execute(select(Patient).where(Patient.id == order.patient_id))).scalar_one()
    name = (await db.execute(select(User.full_name).where(User.id == p.user_id))).scalar_one()
    return p, name


async def _out(db: AsyncSession, o: LabOrder, patient: Patient, name: str, with_results: bool) -> LabOrderOut:
    rows = await lab_service.results_for(db, o.id)
    out = LabOrderOut(id=o.id, patient_id=o.patient_id, patient_name=name, panels=o.panels, priority=o.priority, status=o.status,
                      has_critical=o.has_critical, created_at=o.created_at, collected_at=o.collected_at, released_at=o.released_at,
                      accession_no=o.accession_no, referring_doctor=o.referring_doctor, sample_verified=o.sample_verified_at is not None, version=o.version,
                      amended_at=o.amended_at, amend_reason=o.amend_reason, n_results=len(rows), n_unverified=sum(1 for r in rows if not r.verified))
    if with_results:
        out.results = [ResultOut.model_validate(r) for r in rows]
        out.calculated = lab_service.calculated_for(rows, patient)
        out.ai_draft, out.explanation = o.ai_draft, o.explanation
        cat = await catalog.load_catalogue(db, o.organization_id)
        out.unconfirmed_ranges = sorted({r.code for r in rows if r.code not in cat.confirmed})
    return out


@router.get("/lab/panels")
async def panels(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    cat = await catalog.load_catalogue(db, user.organization_id)
    return {"panels": [{"code": c, "name": p["name"], "tests": [{"code": a, "name": cat.analytes[a].name, "unit": cat.analytes[a].unit} for a in p["codes"] if a in cat.analytes]}
                       for c, p in cat.panels.items()]}


@router.post("/lab/orders", response_model=LabOrderOut, status_code=status.HTTP_201_CREATED)
async def create_order(payload: LabOrderCreate, user: User = Depends(require_roles(*roles.CAN_ORDER)), db: AsyncSession = Depends(get_db)):
    p = await load_accessible(db, payload.patient_id, user)
    try:
        o = await lab_service.create_order(db, p.id, payload.panels, payload.priority, user, payload.referring_doctor)
    except ValueError as e:
        raise HTTPException(422, str(e))
    audit(db, user, "lab.order", "lab_orders", o.id)
    await db.commit()
    p, name = await _patient_of(db, o)
    return await _out(db, o, p, name, False)


@router.get("/lab/orders", response_model=list[LabOrderOut])
async def worklist(status_: str | None = Query(default=None, alias="status"), user: User = Depends(require_roles(*roles.STAFF)),
                   db: AsyncSession = Depends(get_db)):
    q = select(LabOrder).where(LabOrder.organization_id == user.organization_id).order_by((LabOrder.priority == "urgent").desc(), LabOrder.created_at).limit(200)
    if status_:
        q = q.where(LabOrder.status == status_)
    out = []
    for o in (await db.execute(q)).scalars():
        p, name = await _patient_of(db, o)
        out.append(await _out(db, o, p, name, False))
    return out


@router.get("/lab/orders/{order_id}", response_model=LabOrderOut)
async def order_detail(order_id: uuid.UUID, user: User = Depends(require_roles(*VIEW_RESULTS)), db: AsyncSession = Depends(get_db)):
    o = await _order(db, order_id, user)
    p, name = await _patient_of(db, o)
    audit(db, user, "lab.view", "lab_orders", o.id)
    await db.commit()
    return await _out(db, o, p, name, True)


@router.post("/lab/orders/{order_id}/collect", response_model=LabOrderOut)
async def collect(order_id: uuid.UUID, payload: CollectRequest, user: User = Depends(require_roles(UserRole.ADMIN, UserRole.LAB_TECH, UserRole.NURSE)),
                  db: AsyncSession = Depends(get_db)):
    """Sample collection with a two-identifier patient check (name + date of birth). A mismatch is refused and logged."""
    o = await _order(db, order_id, user)
    p, name = await _patient_of(db, o)
    if o.status != "ordered":
        raise HTTPException(409, "The sample was already collected.")
    check = lab_service.check_identity(p, name, payload.confirm_name, payload.confirm_dob, payload.skip_reason)
    if not (check["name_ok"] and check["second_ok"]):
        audit(db, user, "lab.identity_mismatch", "lab_orders", o.id)
        await db.commit()
        if p.date_of_birth is None and check["name_ok"]:
            raise HTTPException(422, "This patient has no date of birth on file. Say why a second identifier is not available, or add the date of birth first.")
        raise HTTPException(422, "Identity check failed: the name or date of birth does not match this patient. Do not collect. Re-check the patient and the order.")
    o.status, o.collected_at, o.collected_by = "collected", lab_service._now(), user.id
    o.identity_check = {**check, "by": str(user.id), "at": lab_service._now().isoformat()}
    audit(db, user, "lab.collect", "lab_orders", o.id)
    await db.commit()
    return await _out(db, o, p, name, False)


@router.post("/lab/orders/{order_id}/scan", response_model=LabOrderOut)
async def scan_sample(order_id: uuid.UUID, payload: ScanRequest, user: User = Depends(require_roles(*roles.LAB)), db: AsyncSession = Depends(get_db)):
    """Scan (or type) the barcode on the tube. Results cannot be entered until the number matches this order."""
    o = await _order(db, order_id, user)
    p, name = await _patient_of(db, o)
    if o.status not in ("collected", "in_review"):
        raise HTTPException(409, "Collect the sample (with the identity check) before scanning it.")
    if payload.accession_no.strip().upper() != o.accession_no.upper():
        audit(db, user, "lab.sample_mismatch", "lab_orders", o.id)
        await db.commit()
        raise HTTPException(422, "This barcode does not belong to this order. You may be holding a different patient's sample.")
    o.sample_verified_at, o.sample_verified_by = lab_service._now(), user.id
    audit(db, user, "lab.scan_sample", "lab_orders", o.id)
    await db.commit()
    return await _out(db, o, p, name, False)


@router.get("/lab/orders/{order_id}/label.svg")
async def sample_label(order_id: uuid.UUID, user: User = Depends(require_roles(*roles.STAFF)), db: AsyncSession = Depends(get_db)):
    """Printable tube label: lab name, patient, accession number as a Code 128 barcode."""
    o = await _order(db, order_id, user)
    p, name = await _patient_of(db, o)
    from app.services.labels import label_svg
    org_name = (await db.execute(select(Organization.name).where(Organization.id == o.organization_id))).scalar_one()
    return Response(label_svg(org_name, name, o.accession_no, o.panels, o.created_at), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@router.put("/lab/orders/{order_id}/results", response_model=LabOrderOut)
async def submit_results(order_id: uuid.UUID, payload: ResultsSubmit, user: User = Depends(require_roles(*roles.LAB)),
                         db: AsyncSession = Depends(get_db)):
    o = await _order(db, order_id, user)
    p, name = await _patient_of(db, o)
    try:
        await lab_service.upsert_results(db, o, p, [e.model_dump() for e in payload.results], "manual", user)
    except PermissionError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    audit(db, user, "lab.enter_results", "lab_orders", o.id)
    await db.commit()
    return await _out(db, o, p, name, True)


@router.post("/lab/orders/{order_id}/extract")
async def extract_from_report(order_id: uuid.UUID, file: UploadFile = File(...), user: User = Depends(require_roles(*roles.LAB)),
                              db: AsyncSession = Depends(get_db)):
    """Upload the analyser's printed/PDF report; OCR + AI read the numbers; the RULES evaluate them; the technician verifies."""
    o = await _order(db, order_id, user)
    p, name = await _patient_of(db, o)
    if o.sample_verified_at is None:
        raise HTTPException(409, "Scan the sample barcode (accession number) first, so results cannot be entered against the wrong sample.")
    try:
        patient_service.assert_ai_consent(p)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File larger than 15 MB")
    kind = detect_file_kind(data)
    if kind not in ("pdf", "png", "jpeg"):
        raise HTTPException(415, "Only PDF, PNG or JPEG reports are accepted.")
    try:
        text = await run_in_threadpool(extract_text_from_pdf if kind == "pdf" else extract_text_from_image, data)
        if len(text.strip()) < 20:
            raise HTTPException(422, "Could not read any text from this file. Enter the values manually.")
        extracted = await run_in_threadpool(groq_client.extract_lab_values, scrub_text(text, [name]))
    except groq_client.GroqNotConfiguredError as e:
        raise HTTPException(503, str(e))
    except HTTPException:
        raise
    except Exception:
        logger.exception("Lab extraction failed for order %s", order_id)
        raise HTTPException(502, "The AI extraction service failed. Please enter the values manually or try again.")
    entries, unmapped, seen = [], [], set()
    cat = await catalog.load_catalogue(db, o.organization_id)
    for r in extracted:
        code = cat.resolve(r["name"])
        if code is None:
            unmapped.append(r)
        elif code not in seen:
            seen.add(code)
            entries.append({"code": code, "value": r["value"], "unit": r["unit"]})
    if entries:
        await lab_service.upsert_results(db, o, p, entries, "ocr_ai", user)
    audit(db, user, "lab.ai_extract", "lab_orders", o.id)
    await db.commit()
    return {"order": await _out(db, o, p, name, True), "unmapped": unmapped,
            "note": "AI-read values are UNVERIFIED. Compare each with the original report and verify or correct it before release."}


@router.patch("/lab/orders/{order_id}/results/{result_id}", response_model=LabOrderOut)
async def patch_result(order_id: uuid.UUID, result_id: uuid.UUID, payload: ResultPatch, user: User = Depends(require_roles(*roles.LAB)),
                       db: AsyncSession = Depends(get_db)):
    o = await _order(db, order_id, user)
    if o.status == "released":
        raise HTTPException(409, "Released orders cannot be changed.")
    row = (await db.execute(select(LabResult).where(LabResult.id == result_id, LabResult.order_id == order_id))).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Result not found")
    p, name = await _patient_of(db, o)
    if payload.value is not None or payload.unit is not None:
        await lab_service.re_evaluate(db, o, p, row, payload.value, payload.unit, user)
    if payload.verified is not None:
        row.verified, row.verified_by = payload.verified, (user.id if payload.verified else None)
    audit(db, user, "lab.edit_result", "lab_results", row.id)
    await db.commit()
    return await _out(db, o, p, name, True)


@router.delete("/lab/orders/{order_id}/results/{result_id}", response_model=LabOrderOut)
async def delete_result(order_id: uuid.UUID, result_id: uuid.UUID, user: User = Depends(require_roles(*roles.LAB)), db: AsyncSession = Depends(get_db)):
    o = await _order(db, order_id, user)
    if o.status == "released":
        raise HTTPException(409, "Released orders cannot be changed.")
    row = (await db.execute(select(LabResult).where(LabResult.id == result_id, LabResult.order_id == order_id))).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Result not found")
    await db.delete(row)
    await db.flush()
    await lab_service._refresh_flags(db, o)
    audit(db, user, "lab.delete_result", "lab_results", result_id)
    await db.commit()
    p, name = await _patient_of(db, o)
    return await _out(db, o, p, name, True)


@router.post("/lab/orders/{order_id}/draft-explanation", response_model=LabOrderOut)
async def draft_explanation(order_id: uuid.UUID, payload: DraftRequest, user: User = Depends(require_roles(*roles.LAB)),
                            db: AsyncSession = Depends(get_db)):
    o = await _order(db, order_id, user)
    p, name = await _patient_of(db, o)
    try:
        patient_service.assert_ai_consent(p)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    rows = await lab_service.results_for(db, o.id)
    if not rows:
        raise HTTPException(422, "Enter or extract results first.")
    calc = lab_service.calculated_for(rows, p)
    try:
        draft = await run_in_threadpool(groq_client.draft_lab_explanation, lab_service.explanation_inputs(rows, calc), payload.language,
                                        patient_service.age_years(p), patient_service.sex_code(p.gender))
    except groq_client.GroqNotConfiguredError as e:
        raise HTTPException(503, str(e))
    except Exception:
        logger.exception("Explanation draft failed for order %s", order_id)
        raise HTTPException(502, "The AI service failed. You can write the summary yourself and release.")
    o.ai_draft = {**draft, "language": payload.language, "generated_at": lab_service._now().isoformat()}
    audit(db, user, "lab.ai_draft", "lab_orders", o.id)
    await db.commit()
    return await _out(db, o, p, name, True)


@router.post("/lab/orders/{order_id}/release", response_model=LabOrderOut)
async def release(order_id: uuid.UUID, payload: ReleaseRequest, user: User = Depends(require_roles(*roles.LAB)), db: AsyncSession = Depends(get_db)):
    o = await _order(db, order_id, user)
    p, name = await _patient_of(db, o)
    if o.status == "released":
        raise HTTPException(409, "Already released.")
    rows = await lab_service.results_for(db, o.id)
    if not rows:
        raise HTTPException(422, "No results to release.")
    if any(not r.verified for r in rows):
        raise HTTPException(422, "Verify every result first (AI-read values must be checked against the source).")
    if any(r.severity == 3 for r in rows):
        raise HTTPException(422, "A value is physiologically implausible — correct or remove it before release.")
    if o.has_critical and not payload.acknowledge_critical:
        raise HTTPException(422, "This order has CRITICAL values. Tick 'critical values acknowledged' to confirm the escalation was handled.")
    codes = {r.code for r in rows}
    ai_used = o.ai_draft is not None
    o.explanation = {
        "summary": (payload.summary or "").strip() or lab_service.default_summary(rows, payload.language),
        "items": [i.model_dump() for i in payload.items if i.code in codes],
        "when_to_seek_care": payload.when_to_seek_care or "",
        "language": payload.language, "ai_assisted": ai_used, "approved_by": user.full_name,
        "approved_at": lab_service._now().isoformat(), "version": o.version, "amended": o.version > 1, "amend_reason": o.amend_reason,
    }
    o.status, o.released_at, o.released_by = "released", lab_service._now(), user.id
    audit(db, user, "lab.release", "lab_orders", o.id)
    await db.commit()
    patient_user = (await db.execute(select(User).where(User.id == p.user_id))).scalar_one()
    await notify.notify_user(db, patient_user, "report_corrected" if o.version > 1 else "report_ready")
    if o.has_critical:
        await alert_service.raise_alerts_if_critical(db, o.patient_id, [{"vital": "lab_critical", "value": float(sum(1 for r in rows if r.severity == 2)),
                                                                           "rule": "critical lab result released"}])
    return await _out(db, o, p, name, True)


# ---------------- patient-facing / per-patient ----------------

@router.get("/patients/{patient_id}/lab/orders", response_model=list[LabOrderOut])
async def patient_orders(patient_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    p = await load_accessible(db, patient_id, user)
    q = select(LabOrder).where(LabOrder.patient_id == p.id).order_by(LabOrder.created_at.desc()).limit(100)
    is_patient = user.role == UserRole.PATIENT
    out = []
    name = (await db.execute(select(User.full_name).where(User.id == p.user_id))).scalar_one()
    for o in (await db.execute(q)).scalars():
        released = o.status == "released"
        if is_patient and not released:
            out.append(LabOrderOut(id=o.id, patient_id=o.patient_id, panels=o.panels, priority=o.priority, status=o.status, has_critical=False,
                                   created_at=o.created_at, collected_at=o.collected_at, released_at=None, accession_no=o.accession_no,
                                   version=o.version, amended_at=o.amended_at, amend_reason=o.amend_reason))   # status only, no values
            continue
        if not is_patient and user.role not in VIEW_RESULTS:
            out.append(await _out(db, o, p, name, False))
            continue
        out.append(await _out(db, o, p, name, True))
    if is_patient:
        audit(db, user, "lab.patient_view", "lab_orders", p.id)
        await db.commit()
    return out


@router.get("/patients/{patient_id}/lab/trends/{code}")
async def trend(patient_id: uuid.UUID, code: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    p = await load_accessible(db, patient_id, user)
    if code not in (await catalog.load_catalogue(db, p.organization_id)).analytes:
        raise HTTPException(404, "Unknown test code")
    if user.role not in (*VIEW_RESULTS, UserRole.PATIENT):
        raise HTTPException(403, "Your role cannot view lab values.")
    q = (select(LabResult, LabOrder).join(LabOrder, LabOrder.id == LabResult.order_id)
         .where(LabResult.patient_id == p.id, LabResult.code == code, LabOrder.status == "released").order_by(LabOrder.released_at))
    pts = [{"value": float(r.value), "at": (o.released_at or o.created_at).isoformat(), "flag": r.flag} for r, o in (await db.execute(q)).all()]
    cat = await catalog.load_catalogue(db, p.organization_id)
    a = cat.analytes[code]
    return {"code": code, "name": a.name, "unit": a.unit, "points": pts}


# ---------------- amendments and printable report ----------------

@router.post("/lab/orders/{order_id}/amend", response_model=LabOrderOut)
async def amend(order_id: uuid.UUID, payload: AmendRequest, user: User = Depends(require_roles(*roles.LAB)), db: AsyncSession = Depends(get_db)):
    """Reopen a released report to correct it. The released version is kept as a snapshot; the patient sees 'under correction'
    until a new version is verified and released."""
    o = await _order(db, order_id, user)
    p, name = await _patient_of(db, o)
    if o.status != "released":
        raise HTTPException(409, "Only a released report can be amended.")
    rows = await lab_service.results_for(db, o.id)
    released_by = (await db.execute(select(User.full_name).where(User.id == o.released_by))).scalar_one_or_none() if o.released_by else None
    db.add(LabOrderRevision(order_id=o.id, version=o.version, reason=payload.reason.strip(), created_by=user.id, snapshot={
        "results": [ResultOut.model_validate(r).model_dump(mode="json") for r in rows], "explanation": o.explanation,
        "released_at": o.released_at.isoformat() if o.released_at else None, "released_by": released_by,
        "calculated": lab_service.calculated_for(rows, p)}))
    o.version += 1
    o.amended_at, o.amend_reason = lab_service._now(), payload.reason.strip()
    o.status, o.explanation, o.ai_draft = "in_review", None, None
    audit(db, user, "lab.amend", "lab_orders", o.id)
    await db.commit()
    return await _out(db, o, p, name, True)


@router.get("/lab/orders/{order_id}/revisions")
async def revisions(order_id: uuid.UUID, user: User = Depends(require_roles(*VIEW_RESULTS)), db: AsyncSession = Depends(get_db)):
    o = await _order(db, order_id, user)
    rows = (await db.execute(select(LabOrderRevision, User.full_name).join(User, User.id == LabOrderRevision.created_by)
                             .where(LabOrderRevision.order_id == o.id).order_by(LabOrderRevision.version))).all()
    return [{"version": r.version, "reason": r.reason, "amended_by": by, "amended_at": r.created_at.isoformat(), "snapshot": r.snapshot} for r, by in rows]


@router.get("/lab/orders/{order_id}/report.pdf")
async def report_pdf(order_id: uuid.UUID, draft: bool = Query(default=False), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Printable report. A patient gets their own released report; lab staff can also preview a draft before releasing."""
    o = await _order(db, order_id, user)
    p, name = await _patient_of(db, o)
    if user.role == UserRole.PATIENT:
        if p.user_id != user.id or o.status != "released" or draft:
            raise HTTPException(403, "Not allowed.")
    elif user.role not in VIEW_RESULTS:
        raise HTTPException(403, "Your role cannot print lab reports.")
    elif draft:
        if user.role not in (UserRole.ADMIN, UserRole.LAB_TECH):
            raise HTTPException(403, "Only the lab can preview a draft.")
    elif o.status != "released":
        raise HTTPException(409, "The report is not released yet. Use the draft preview.")
    pdf = await lab_report.render(db, o, p, name, draft)
    if pdf is None:
        raise HTTPException(422, "No results to print.")
    audit(db, user, "lab.report_pdf", "lab_orders", o.id)
    await db.commit()
    return Response(pdf, media_type="application/pdf", headers={"Cache-Control": "no-store", "Content-Disposition": f'inline; filename="report-{o.accession_no}.pdf"'})
