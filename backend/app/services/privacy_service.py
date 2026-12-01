"""
Patient data rights (India's DPDP Act, 2023): a copy of one's data, and erasure.

Export: everything we hold about the patient, but only RELEASED results (an unverified or unreleased value is shown as 'in progress'; releasing it
would bypass the human check that exists to protect the patient).

Erasure is not a delete button. Clinical records and invoices are subject to legal retention, so a request goes to an administrator who either
  * rejects it with a written reason,
  * closes the account (login, contact details, uploaded outside reports, consents are removed; the lab's own clinical records stay until the
    retention period ends), or
  * erases everything that may lawfully be erased, once the retention period has passed and no work is still in progress.
Invoices are financial records and are always kept, with the patient shown as 'Erased patient'.
"""
import io
import json
import secrets
import zipfile
from datetime import timedelta

from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.alert import Alert
from app.models.audit_log import AuditLog
from app.models.billing import Invoice, Payment
from app.models.imaging_study import ImagingStudy
from app.models.instrument import InstrumentMessage
from app.models.lab import LabOrder, LabResult
from app.models.medical_history import MedicalHistory
from app.models.org import AuthToken, LabOrderRevision, Notification, Organization
from app.models.patient import Patient
from app.models.report import Report
from app.models.risk_score import RiskScore
from app.models.user import User
from app.models.vitals import Vitals
from app.services import lab_report, lab_service, mfa as mfa_svc
from app.services.storage import delete_file, detect_file_kind, load_decrypted

MAX_EXPORT_BYTES = 150 * 1024 * 1024


class PrivacyError(Exception):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


def _now():
    return lab_service._now()


async def reauthenticate(db: AsyncSession, user: User, password: str, code: str | None) -> None:
    """Exports and erasure requests need the password again (and the authenticator code if two-step verification is on)."""
    from app.core.security import verify_password
    if not verify_password(password, user.password_hash):
        raise PrivacyError("Password is incorrect.", 400)
    if user.mfa_enabled:
        if not code:
            raise PrivacyError("Enter the 6-digit code from your authenticator app.", 400)
        step = mfa_svc.verify_totp(mfa_svc.decrypt_secret(user.mfa_secret_enc), code, user.mfa_last_step)
        if step is None:
            raise PrivacyError("That code is not correct.", 400)
        user.mfa_last_step = step


async def _patient_user(db: AsyncSession, p: Patient) -> User:
    return (await db.execute(select(User).where(User.id == p.user_id))).scalar_one()


# ---------------- export ----------------

async def build_export(db: AsyncSession, p: Patient) -> bytes:
    u = await _patient_user(db, p)
    org = (await db.execute(select(Organization).where(Organization.id == p.organization_id))).scalar_one()
    ids = {str(p.id)}
    files: dict[str, bytes] = {}
    size = 0

    def add_file(name: str, data: bytes):
        nonlocal size
        size += len(data)
        if size > MAX_EXPORT_BYTES:
            raise PrivacyError("Your data is too large to download in one go. Please ask the laboratory to prepare it for you.", 413)
        files[name] = data

    orders = (await db.execute(select(LabOrder).where(LabOrder.patient_id == p.id).order_by(LabOrder.created_at))).scalars().all()
    lab = []
    for o in orders:
        ids.add(str(o.id))
        entry = {"accession_no": o.accession_no, "panels": o.panels, "status": o.status, "ordered_at": o.created_at, "referring_doctor": o.referring_doctor, "version": o.version}
        if o.status == "released":
            rows = await lab_service.results_for(db, o.id)
            entry.update({"released_at": o.released_at, "amended_at": o.amended_at, "amend_reason": o.amend_reason, "explanation": o.explanation,
                          "results": [{"test": r.name, "value": float(r.value), "unit": r.unit, "reference_range": r.ref_text, "flag": r.flag} for r in rows],
                          "calculated": lab_service.calculated_for(rows, p)})
            revs = (await db.execute(select(LabOrderRevision).where(LabOrderRevision.order_id == o.id).order_by(LabOrderRevision.version))).scalars().all()
            entry["earlier_versions"] = [{"version": r.version, "corrected_because": r.reason, "results": [{"test": x.get("name"), "value": x.get("value"), "unit": x.get("unit")} for x in r.snapshot.get("results", [])]} for r in revs]
            pdf = await lab_report.render(db, o, p, u.full_name, False)
            if pdf:
                add_file(f"lab_reports/{o.accession_no}.pdf", pdf)
        else:
            entry["note"] = "This test is still in progress. Results appear here once the laboratory has verified and released them."
        lab.append(entry)

    studies = (await db.execute(select(ImagingStudy).where(ImagingStudy.patient_id == p.id).order_by(ImagingStudy.created_at))).scalars().all()
    imaging = []
    for s in studies:
        ids.add(str(s.id))
        entry = {"modality": s.modality, "body_part": s.body_part, "status": s.status, "ordered_at": s.created_at, "referring_doctor": s.referring_doctor}
        if s.status == "released":
            entry.update({"released_at": s.released_at, "summary": s.patient_summary, "estimated_dose_msv": float(s.est_dose_msv or 0), "safety_screening_answers": (s.screening or {}).get("answers")})
            if s.image_path:
                try:
                    data = load_decrypted(s.image_path)
                    kind = s.image_kind or detect_file_kind(data) or "bin"
                    add_file(f"imaging/{s.modality}-{s.body_part}-{str(s.id)[:8]}.{ {'jpeg': 'jpg', 'dicom': 'dcm'}.get(kind, kind) }", data)
                except FileNotFoundError:
                    entry["image_note"] = "The image file is no longer available."
        else:
            entry["note"] = "This scan is still in progress."
        imaging.append(entry)

    reports = (await db.execute(select(Report).where(Report.patient_id == p.id, Report.deleted_at.is_(None)).order_by(Report.uploaded_at))).scalars().all()
    uploaded = []
    for r in reports:
        ids.add(str(r.id))
        uploaded.append({"uploaded_at": r.uploaded_at, "language": r.language, "ai_summary": r.ai_summary, "abnormal_values": r.abnormal_values})
        try:
            data = load_decrypted(r.file_url)
            kind = detect_file_kind(data) or "bin"
            add_file(f"uploaded_reports/{str(r.id)[:8]}.{ {'jpeg': 'jpg'}.get(kind, kind) }", data)
        except FileNotFoundError:
            pass

    invoices = (await db.execute(select(Invoice).where(Invoice.patient_id == p.id).order_by(Invoice.issued_at))).scalars().all()
    bills = []
    for i in invoices:
        ids.add(str(i.id))
        pays = (await db.execute(select(Payment).where(Payment.invoice_id == i.id).order_by(Payment.received_at))).scalars().all()
        bills.append({"invoice_no": i.invoice_no, "issued_at": i.issued_at, "status": i.status, "lines": [{"description": l["description"], "amount": l["amount"]} for l in i.lines],
                      "subtotal": i.subtotal, "discount": i.discount, "tax": i.tax_amount, "total": i.total,
                      "payments": [{"kind": x.kind, "amount": x.amount, "method": x.method, "at": x.received_at} for x in pays]})

    vitals = (await db.execute(select(Vitals).where(Vitals.patient_id == p.id).order_by(Vitals.recorded_at))).scalars().all()
    alerts = (await db.execute(select(Alert).where(Alert.patient_id == p.id).order_by(Alert.sent_at))).scalars().all()
    hist = (await db.execute(select(MedicalHistory).where(MedicalHistory.patient_id == p.id))).scalars().all()
    risks = (await db.execute(select(RiskScore).where(RiskScore.patient_id == p.id).order_by(RiskScore.computed_at))).scalars().all()
    notes = (await db.execute(select(Notification).where(Notification.user_id == u.id).order_by(Notification.created_at).limit(1000))).scalars().all()
    # who looked at this person's records: the times, the kind of action and the role. Staff names are not disclosed.
    log = (await db.execute(select(AuditLog.timestamp, AuditLog.action, AuditLog.resource, User.role).join(User, User.id == AuditLog.user_id, isouter=True)
                            .where(or_(AuditLog.resource_id.in_(ids), AuditLog.user_id == u.id)).order_by(AuditLog.timestamp.desc()).limit(2000))).all()

    data = {
        "about_this_file": {"generated_at": _now(), "laboratory": org.name, "privacy_contact": {"name": org.grievance_officer_name, "email": org.grievance_officer_email},
                            "retention_years": org.retention_years},
        "account": {"name": u.full_name, "email": u.email, "phone": u.phone, "email_confirmed": u.email_verified, "two_step_verification": u.mfa_enabled, "created_at": u.created_at,
                    "notification_choices": {"email": u.notify_email, "sms": u.notify_sms, "whatsapp": u.notify_whatsapp}},
        "profile": {"date_of_birth": p.date_of_birth, "gender": p.gender, "blood_group": p.blood_group, "height_cm": p.height_cm, "weight_kg": p.weight_kg,
                    "emergency_contact": {"name": p.emergency_contact_name, "phone": p.emergency_contact_phone}},
        "consent": {"ai_assistance": p.ai_consent, "recorded_at": p.ai_consent_at, "method": p.consent_method},
        "medical_history": [{"condition": h.condition, "diagnosed_at": h.diagnosed_at, "notes": h.notes} for h in hist],
        "vitals": [{"recorded_at": v.recorded_at, "heart_rate": v.heart_rate, "bp_systolic": v.bp_systolic, "bp_diastolic": v.bp_diastolic, "spo2": v.spo2, "temperature": v.temperature,
                    "respiration": v.respiration, "blood_sugar": v.blood_sugar, "news2_score": v.news2_score, "news2_band": v.news2_band} for v in vitals],
        "alerts": [{"sent_at": a.sent_at, "message": a.message, "via": a.sent_via} for a in alerts],
        "risk_estimates": [{"computed_at": r.computed_at, "type": r.risk_type.value if hasattr(r.risk_type, "value") else r.risk_type, "score_pct": r.score_pct, "reasoning": r.reasoning} for r in risks],
        "lab_tests": lab, "scans": imaging, "reports_you_uploaded": uploaded, "invoices": bills,
        "messages_sent_to_you": [{"at": n.created_at, "channel": n.channel, "template": n.template, "status": n.status} for n in notes],
        "who_accessed_your_records": [{"at": t, "action": a, "record_type": r, "by_role": (role.value if hasattr(role, "value") else role) or "system"} for t, a, r, role in log],
    }
    readme = (f"Your data from {org.name}\n\nGenerated {_now():%d %b %Y %H:%M} UTC.\n\n"
              "data.json   everything we hold about you, in a readable text format.\n"
              "lab_reports/   your released lab reports as PDF files.\nimaging/   your released scan images.\nuploaded_reports/   files you uploaded yourself.\n\n"
              "Tests or scans that are still in progress are listed without results. They appear once the laboratory has verified and released them.\n"
              f"Questions or complaints about your data: {org.grievance_officer_name or 'the laboratory'} {org.grievance_officer_email or ''}\n"
              "Keep this file private: it contains your health information.\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", readme)
        z.writestr("data.json", json.dumps(jsonable_encoder(data), indent=2, ensure_ascii=False))
        for name, content in files.items():
            z.writestr(name, content)
    return buf.getvalue()


# ---------------- retention and erasure ----------------

async def retention_status(db: AsyncSession, p: Patient, org: Organization) -> dict:
    released_lab = (await db.execute(select(func.count(), func.max(LabOrder.released_at)).where(LabOrder.patient_id == p.id, LabOrder.status == "released"))).one()
    released_img = (await db.execute(select(func.count(), func.max(ImagingStudy.released_at)).where(ImagingStudy.patient_id == p.id, ImagingStudy.status == "released"))).one()
    vit = (await db.execute(select(func.count(), func.max(Vitals.recorded_at)).where(Vitals.patient_id == p.id))).one()
    active = (await db.execute(select(func.count()).select_from(LabOrder).where(LabOrder.patient_id == p.id, LabOrder.status != "released"))).scalar_one() \
        + (await db.execute(select(func.count()).select_from(ImagingStudy).where(ImagingStudy.patient_id == p.id, ImagingStudy.status != "released"))).scalar_one()
    latest = max([d for d in (released_lab[1], released_img[1], vit[1]) if d is not None], default=None)
    erasable_at = latest + timedelta(days=365 * org.retention_years) if latest else None
    reasons = []
    if active:
        reasons.append(f"{active} order(s) or scan(s) are still in progress.")
    if erasable_at and erasable_at > _now():
        reasons.append(f"Clinical records must be kept until {erasable_at:%d %b %Y} ({org.retention_years} years after the latest record).")
    return {"clinical_records": {"lab_reports": released_lab[0], "scans": released_img[0], "vitals": vit[0]}, "in_progress": active,
            "retention_years": org.retention_years, "earliest_full_erasure": erasable_at.isoformat() if erasable_at else None, "can_erase": not reasons, "blocking_reasons": reasons}


async def _drop_uploaded_reports(db: AsyncSession, p: Patient) -> int:
    rows = (await db.execute(select(Report).where(Report.patient_id == p.id))).scalars().all()
    for r in rows:
        delete_file(r.file_url)
        await db.delete(r)
    return len(rows)


async def _close_login(db: AsyncSession, u: User) -> None:
    """The person can no longer sign in and no contact details or choices remain. The address is freed so it can be used again."""
    from app.services import auth_service
    await auth_service._revoke_all(db, u.id)
    await db.execute(delete(AuthToken).where(AuthToken.user_id == u.id))
    await db.execute(delete(Notification).where(Notification.user_id == u.id))
    u.is_active, u.phone = False, None
    u.notify_email = u.notify_sms = u.notify_whatsapp = False
    u.mfa_enabled, u.mfa_secret_enc, u.mfa_recovery, u.mfa_last_step = False, None, None, None
    u.email = f"closed-{secrets.token_hex(8)}@invalid.invalid"
    u.password_hash = hash_password(secrets.token_urlsafe(32) + "Aa1")


async def close_account(db: AsyncSession, p: Patient) -> dict:
    u = await _patient_user(db, p)
    n = await _drop_uploaded_reports(db, p)
    p.emergency_contact_name = p.emergency_contact_phone = None
    p.ai_consent, p.ai_consent_at = False, None
    await _close_login(db, u)
    return {"uploaded_reports_deleted": n}


async def erase_patient(db: AsyncSession, p: Patient) -> dict:
    u = await _patient_user(db, p)
    counts = {"uploaded_reports": await _drop_uploaded_reports(db, p)}
    order_ids = list((await db.execute(select(LabOrder.id).where(LabOrder.patient_id == p.id))).scalars())
    if order_ids:
        await db.execute(delete(InstrumentMessage).where(InstrumentMessage.order_id.in_(order_ids)))
        await db.execute(delete(LabOrderRevision).where(LabOrderRevision.order_id.in_(order_ids)))
        await db.execute(delete(LabResult).where(LabResult.order_id.in_(order_ids)))
        await db.execute(delete(LabOrder).where(LabOrder.id.in_(order_ids)))
    counts["lab_orders"] = len(order_ids)
    studies = (await db.execute(select(ImagingStudy).where(ImagingStudy.patient_id == p.id))).scalars().all()
    for s in studies:
        delete_file(s.image_path)
        await db.delete(s)
    counts["scans"] = len(studies)
    for model, key in ((Vitals, "vitals"), (Alert, "alerts"), (RiskScore, "risk_estimates"), (MedicalHistory, "medical_history")):
        counts[key] = (await db.execute(delete(model).where(model.patient_id == p.id))).rowcount
    p.date_of_birth = p.gender = p.blood_group = p.height_cm = p.weight_kg = None
    p.emergency_contact_name = p.emergency_contact_phone = None
    p.ai_consent, p.ai_consent_at, p.consent_method, p.deleted_at = False, None, None, _now()
    await _close_login(db, u)
    u.full_name = "Erased patient"
    return counts
