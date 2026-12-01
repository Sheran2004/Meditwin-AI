"""
Sample data for demonstrations, so dashboards are not empty when you show MediTwin to someone.

    python -m app.demo_data seed            create the demo laboratory with sample staff, patients, results, bills and more
    python -m app.demo_data seed --reset    wipe the demo laboratory first, then create it again
    python -m app.demo_data wipe            remove the demo laboratory and everything in it

Safety: everything goes into its own laboratory (link name "demo"). Your real laboratory is never touched. All demo e-mail addresses end in
@demo.example.com (a reserved example domain, never a real inbox), no real person's data is used, and the script refuses to run in production unless you set
ALLOW_DEMO_IN_PRODUCTION=1 (do that only on a separate demo server). Passwords are random and printed once.
"""
import argparse
import asyncio
import hashlib
import io
import os
import random
import secrets
import sys
from datetime import datetime, timedelta, timezone

from PIL import Image, ImageDraw, ImageFilter
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import AsyncSessionLocal
from app.imaging import qc
from app.models.billing import ServicePrice
from app.models.imaging_study import ImagingStudy
from app.models.instrument import Instrument, InstrumentCode, InstrumentMessage
from app.models.org import AnalyteOverride, LabOrderRevision, Notification, Organization
from app.models.patient import Patient
from app.models.privacy import ErasureRequest
from app.models.user import User, UserRole
from app.rules import dose, imaging_rules
from app.services import billing_service as bs, catalog, lab_service, vitals_service
from app.services.storage import delete_file, save_encrypted

SLUG, DOMAIN = "demo", "demo.example.com"
RNG = random.Random(20261110)                          # the same demo every time

FIRST_F = ["Asha", "Meera", "Priya", "Kavya", "Sunita", "Anjali", "Farah", "Lakshmi", "Neha", "Ritu", "Shabana", "Divya"]
FIRST_M = ["Rahul", "Amit", "Suresh", "Vikram", "Imran", "Arjun", "Manoj", "Rohan", "Deepak", "Sanjay", "Naveen", "Faisal"]
LAST = ["Verma", "Nair", "Sharma", "Iyer", "Khan", "Gupta", "Reddy", "Menon", "Singh", "Patel", "Das", "Joshi", "Mehta", "Rao"]
DOCTORS = ["Dr. A. Sharma, City Clinic", "Dr. S. Iyer", "Dr. M. Khan, Green Park Clinic", "Dr. R. Gupta", "Dr. P. Menon, Family Care", None, None]
PANEL_PRICE = {"CBC": 350, "LFT": 650, "KFT": 600, "LIPID": 550, "DIABETES": 400, "THYROID": 700, "VIT": 1200, "ELEC": 450, "IRON": 900, "CARDIAC": 800, "COAG": 750, "HORMONE": 1100, "PANCREAS": 700}
IMG_BASE = {"xray": 400, "ct": 3500, "mri": 6500, "ultrasound": 900}


def ago(days: float = 0, hours: float = 0) -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days, hours=hours)


# ---------------- wipe ----------------

WIPE = [
    "DELETE FROM instrument_messages WHERE organization_id = :o",
    "DELETE FROM instrument_codes WHERE instrument_id IN (SELECT id FROM instruments WHERE organization_id = :o)",
    "DELETE FROM instruments WHERE organization_id = :o",
    "DELETE FROM erasure_requests WHERE organization_id = :o",
    "DELETE FROM notifications WHERE organization_id = :o",
    "DELETE FROM lab_order_revisions WHERE order_id IN (SELECT id FROM lab_orders WHERE organization_id = :o)",
    "DELETE FROM lab_results WHERE order_id IN (SELECT id FROM lab_orders WHERE organization_id = :o)",
    "DELETE FROM lab_orders WHERE organization_id = :o",
    "DELETE FROM imaging_studies WHERE organization_id = :o",
    "DELETE FROM payments WHERE organization_id = :o",
    "DELETE FROM invoices WHERE organization_id = :o",
    "DELETE FROM invoice_counters WHERE organization_id = :o",
    "DELETE FROM service_prices WHERE organization_id = :o",
    "DELETE FROM analyte_history WHERE organization_id = :o",
    "DELETE FROM analyte_overrides WHERE organization_id = :o",
    "DELETE FROM accession_counters WHERE organization_id = :o",
    "DELETE FROM vitals WHERE patient_id IN (SELECT id FROM patients WHERE organization_id = :o)",
    "DELETE FROM alerts WHERE patient_id IN (SELECT id FROM patients WHERE organization_id = :o)",
    "DELETE FROM risk_scores WHERE patient_id IN (SELECT id FROM patients WHERE organization_id = :o)",
    "DELETE FROM medical_history WHERE patient_id IN (SELECT id FROM patients WHERE organization_id = :o)",
    "DELETE FROM reports WHERE patient_id IN (SELECT id FROM patients WHERE organization_id = :o)",
    "DELETE FROM patients WHERE organization_id = :o",
    "DELETE FROM refresh_tokens WHERE user_id IN (SELECT id FROM users WHERE organization_id = :o)",
    "DELETE FROM auth_tokens WHERE user_id IN (SELECT id FROM users WHERE organization_id = :o)",
    "DELETE FROM audit_logs WHERE organization_id = :o OR user_id IN (SELECT id FROM users WHERE organization_id = :o)",
    "DELETE FROM users WHERE organization_id = :o",
    "DELETE FROM organizations WHERE id = :o",
]


async def wipe(db: AsyncSession) -> bool:
    org = (await db.execute(select(Organization).where(Organization.slug == SLUG))).scalar_one_or_none()
    if org is None:
        return False
    for path in (await db.execute(select(ImagingStudy.image_path).where(ImagingStudy.organization_id == org.id))).scalars():
        delete_file(path)
    for s in WIPE:
        await db.execute(text(s), {"o": org.id})
    await db.commit()
    return True


# ---------------- sample values ----------------

def sample_value(a, sex: str, mode: str) -> float:
    """A believable value for a test. mode: normal | high | low | crit_low | crit_high."""
    rng = a.ranges.get(sex) or a.ranges.get("ANY") or next(iter(a.ranges.values()))
    lo, hi = rng
    if mode == "normal":
        v = RNG.uniform(lo, hi) if lo is not None and hi is not None else (RNG.uniform(0.25 * hi, 0.9 * hi) if hi is not None else lo * RNG.uniform(1.05, 1.5))
    elif mode == "high":
        top = hi if hi is not None else lo * 2
        v = top * RNG.uniform(1.08, 1.35)
    elif mode == "low":
        bottom = lo if lo is not None else hi * 0.5
        v = bottom * RNG.uniform(0.7, 0.92)
    elif mode == "crit_low" and a.crit_low is not None:
        v = a.crit_low * RNG.uniform(0.7, 0.95)
    elif mode == "crit_high" and a.crit_high is not None:
        v = a.crit_high * RNG.uniform(1.03, 1.2)
    else:
        v = RNG.uniform(lo or 0, hi or (lo or 1) * 2)
    return round(v, 2 if abs(v) < 10 else 1 if abs(v) < 200 else 0)


def pick_mode(code: str, force: dict) -> str:
    if code in force:
        return force[code]
    r = RNG.random()
    return "normal" if r < 0.72 else "high" if r < 0.86 else "low"


def synthetic_xray(seed: int) -> Image.Image:
    """A plain stand-in picture (soft shapes on a dark ground). It is not a real X-ray."""
    r = random.Random(seed)
    img = Image.new("L", (640, 640), 18)
    d = ImageDraw.Draw(img)
    for x in range(640):
        d.line([(x, 0), (x, 640)], fill=int(18 + 40 * abs(x - 320) / 320))
    d.ellipse([110, 90, 300, 520], fill=70)
    d.ellipse([340, 90, 530, 520], fill=70)
    d.rectangle([300, 40, 340, 600], fill=150)
    for i in range(9):
        y = 130 + i * 45
        d.arc([60 + r.randint(-8, 8), y, 580, y + 120], 200, 340, fill=120, width=4)
    return img.filter(ImageFilter.GaussianBlur(2.2))


# ---------------- seed ----------------

async def seed(db: AsyncSession) -> dict:
    org = Organization(name="Demo Diagnostics (sample data)", slug=SLUG, address="Sample Road, Demo City 000000", phone="0000-000000", email=f"lab@{DOMAIN}",
                       accreditation="SAMPLE DATA. Not a real accreditation.", report_footer="Sample data for demonstration. This is not a real laboratory.",
                       signatory_name="Dr. Sample Pathologist", signatory_title="Consultant Pathologist (sample)", accession_prefix="DEMO",
                       grievance_officer_name="Demo Privacy Officer", grievance_officer_email=f"privacy@{DOMAIN}", retention_years=5)
    db.add(org)
    await db.flush()
    creds: dict[str, tuple[str, str]] = {}

    def mk_user(key: str, name: str, role: UserRole, known: bool = True) -> User:
        pw = secrets.token_urlsafe(12) + "Aa1" if known else secrets.token_urlsafe(32) + "Aa1"
        u = User(email=f"{key}@{DOMAIN}", password_hash=hash_password(pw), full_name=name, role=role, organization_id=org.id, must_change_password=False, email_verified_at=ago())
        db.add(u)
        if known:
            creds[key] = (u.email, pw)
        return u

    admin = mk_user("admin", "Demo Admin", UserRole.ADMIN)
    rec = mk_user("reception", "Ritu Reception", UserRole.RECEPTION)
    lab = mk_user("lab", "Lalit Lab Technician", UserRole.LAB_TECH)
    nurse = mk_user("nurse", "Nandini Nurse", UserRole.NURSE)
    rad = mk_user("radiology", "Ravi Radiology Tech", UserRole.RADIOLOGY_TECH)
    await db.flush()

    # prices, and ranges already reviewed (so a demo is not covered in warnings)
    for panel, price in PANEL_PRICE.items():
        db.add(ServicePrice(organization_id=org.id, kind="panel", code=panel, price=bs.money(price), updated_by=admin.id))
    for code in bs.IMAGING_CODES:
        mod = code.split(":")[0]
        db.add(ServicePrice(organization_id=org.id, kind="imaging", code=code, price=bs.money(IMG_BASE[mod] + (150 if code.endswith(("spine", "abdomen")) else 0)), updated_by=admin.id))
    cat = await catalog.load_catalogue(db, org.id)
    for code in cat.analytes:
        db.add(AnalyteOverride(organization_id=org.id, code=code, kind="override", data={}, confirmed_at=ago(30), confirmed_by=admin.id))
    await db.flush()

    # patients
    patients: list[tuple[Patient, User]] = []
    for i in range(24):
        female = i % 2 == 0
        first = RNG.choice(FIRST_F if female else FIRST_M)
        name = f"{first} {RNG.choice(LAST)}"
        known = i < 2
        u = mk_user(f"patient{i + 1}" if known else f"p{i + 1}-{secrets.token_hex(3)}", name, UserRole.PATIENT, known=known)
        u.phone = f"+9198{RNG.randint(10000000, 99999999)}" if i % 3 == 0 else None
        u.notify_sms = bool(u.phone)
        await db.flush()
        p = Patient(user_id=u.id, organization_id=org.id, date_of_birth=ago(365 * RNG.randint(8, 74)).date(), gender="female" if female else "male",
                    blood_group=RNG.choice(["A+", "B+", "O+", "AB+", "O-", "A-"]), height_cm=RNG.randint(150, 185), weight_kg=RNG.randint(48, 95),
                    emergency_contact_name="Sample Relative", emergency_contact_phone="+919800000000", ai_consent=True, ai_consent_at=ago(20), consent_method="verbal")
        db.add(p)
        await db.flush()
        patients.append((p, u))

    # lab orders: a realistic mix of stages
    plan = (["released"] * 22) + (["in_review"] * 5) + (["collected"] * 4) + (["ordered"] * 5)
    RNG.shuffle(plan)
    panel_sets = [["CBC"], ["CBC", "LFT"], ["KFT"], ["LIPID"], ["DIABETES"], ["THYROID"], ["CBC", "KFT"], ["VIT"], ["LFT", "LIPID"], ["IRON"], ["CBC", "ELEC"]]
    forced = {0: {"HGB": "crit_low"}, 1: {"CREAT": "crit_high"}, 2: {"K": "crit_high"}}
    released_orders = []
    analyser_order = None
    for n, target in enumerate(plan):
        p, u = patients[n % len(patients)]
        sex = "F" if p.gender == "female" else "M"
        days = RNG.uniform(0.2, 13) if target != "released" else RNG.uniform(1, 13)
        o = await lab_service.create_order(db, p.id, RNG.choice(panel_sets), "urgent" if n % 9 == 0 else "routine", rec, RNG.choice(DOCTORS))
        o.created_at = ago(days)
        if target != "ordered":
            o.status, o.collected_at, o.collected_by = "collected", ago(days - 0.05), lab.id
            o.identity_check = {"name_ok": True, "second_identifier": "dob", "second_ok": True, "by": str(lab.id), "at": ago(days - 0.05).isoformat()}
            if target != "collected":
                o.sample_verified_at, o.sample_verified_by = ago(days - 0.06), lab.id
            await db.flush()
        if target in ("released", "in_review"):
            force = forced.get(n if target == "released" else -1, {})
            entries = []
            for panel in o.panels:
                for code in cat.panels[panel]["codes"][:9]:
                    a = cat.analytes[code]
                    entries.append({"code": code, "value": sample_value(a, sex, pick_mode(code, force)), "unit": a.unit})
            if n == 3:
                entries.insert(0, {"code": "HGB", "value": 6.8, "unit": "g/dL"})
            use_analyser = target == "in_review" and analyser_order is None
            await lab_service.upsert_results(db, o, p, entries, "analyser" if use_analyser else "manual", None if use_analyser else lab)
            if use_analyser:
                analyser_order = o
        if target == "released":
            rows = await lab_service.results_for(db, o.id)
            when = ago(days - 0.3)
            o.status, o.released_at, o.released_by = "released", when, lab.id
            o.explanation = {"summary": lab_service.default_summary(rows, "en"), "items": [], "when_to_seek_care": "Contact your physician if you feel unwell, or sooner if a value is marked critical.",
                             "language": "en", "ai_assisted": False, "approved_by": lab.full_name, "approved_at": when.isoformat(), "version": 1, "amended": False, "amend_reason": None}
            released_orders.append(o)
        await db.flush()

    # two corrected (amended) reports, with the old version kept
    for o in released_orders[:2]:
        rows = await lab_service.results_for(db, o.id)
        db.add(LabOrderRevision(order_id=o.id, version=1, reason="Value transcription corrected after re-run", created_by=lab.id, created_at=ago(0.5),
                                snapshot={"results": [{"name": r.name, "value": float(r.value), "unit": r.unit, "code": r.code} for r in rows], "explanation": o.explanation,
                                          "released_at": o.released_at.isoformat(), "released_by": lab.full_name, "calculated": []}))
        o.version, o.amended_at, o.amend_reason = 2, ago(0.4), "Value transcription corrected after re-run"
        o.explanation = {**o.explanation, "version": 2, "amended": True, "amend_reason": o.amend_reason}

    # scans
    img_plan = [("xray", "chest", "released"), ("xray", "chest", "released"), ("xray", "extremity", "imaged"), ("xray", "spine", "screened"), ("xray", "chest", "ordered"),
                ("ct", "head", "screened"), ("mri", "head", "ordered"), ("ultrasound", "abdomen", "ordered")]
    for k, (mod, part, target) in enumerate(img_plan):
        p, u = patients[(k * 3 + 1) % len(patients)]
        s = ImagingStudy(organization_id=org.id, patient_id=p.id, ordered_by=rec.id, modality=mod, body_part=part, priority="routine", referring_doctor=RNG.choice(DOCTORS),
                         indication="Sample indication (demo data)", created_at=ago(RNG.uniform(1, 9)))
        db.add(s)
        await db.flush()
        if target != "ordered":
            answers = {q["id"]: False for q in imaging_rules.QUESTIONS[mod]}
            ev = imaging_rules.evaluate_screening(mod, answers, None)
            s.screening, s.screening_status, s.status = {"answers": answers, **ev}, ev["status"], "screened"
        if target in ("imaged", "released"):
            img = synthetic_xray(k)
            buf = io.BytesIO()
            img.save(buf, "PNG")
            s.image_path, s.image_kind, s.image_meta = save_encrypted("imaging", buf.getvalue()), "png", {"width": img.width, "height": img.height}
            s.qc = qc.analyze_image(img)
            s.status, s.imaged_at, s.performed_by = "imaged", s.created_at + timedelta(hours=2), rad.id
            s.est_dose_msv = dose.estimate_dose_msv(mod, part)
        if target == "released":
            when = s.imaged_at.strftime("%d %b %Y")
            s.patient_summary = f"Your X-ray ({part}) was completed on {when}. The images are stored securely in your record. Please discuss the result with your physician. This message is not a medical report."
            s.status, s.released_at, s.released_by = "released", s.imaged_at + timedelta(hours=3), rad.id

    # vitals on the wards, including two patients who need attention
    ward = [(patients[i][0], mode) for i, mode in ((0, "ok"), (2, "watch"), (4, "ok"), (6, "high"), (8, "ok"), (10, "sick"), (12, "ok"))]
    for p, mode in ward:
        for step in range(RNG.randint(3, 5)):
            base = {"ok": dict(heart_rate=RNG.randint(62, 86), bp_systolic=RNG.randint(110, 130), bp_diastolic=RNG.randint(70, 84), spo2=RNG.randint(96, 99), temperature=round(RNG.uniform(36.4, 37.2), 1), respiration=RNG.randint(12, 18)),
                    "watch": dict(heart_rate=RNG.randint(95, 108), bp_systolic=RNG.randint(100, 112), bp_diastolic=RNG.randint(62, 72), spo2=RNG.randint(93, 95), temperature=round(RNG.uniform(37.8, 38.4), 1), respiration=RNG.randint(19, 22)),
                    "high": dict(heart_rate=RNG.randint(112, 124), bp_systolic=RNG.randint(92, 100), bp_diastolic=60, spo2=RNG.randint(91, 93), temperature=round(RNG.uniform(38.2, 38.9), 1), respiration=RNG.randint(22, 25), on_oxygen=True),
                    "sick": dict(heart_rate=135, bp_systolic=86, bp_diastolic=52, spo2=89, temperature=39.4, respiration=27, on_oxygen=True, consciousness="confusion")}[mode]
            v, _n, _b = await vitals_service.record_vitals(db, p.id, base, nurse)
            v.recorded_at = ago(hours=(5 - step) * 7 + RNG.randint(0, 3))
        await db.commit()

    # billing: most released work is billed and paid; some partly paid; one voided; one refunded
    reception_org = (await db.execute(select(Organization).where(Organization.id == org.id))).scalar_one()
    invoices = []
    for k, o in enumerate(released_orders[:16]):
        inv = await bs.create_invoice(db, reception_org, o.patient_id, rec, [o.id], [], [], 0, None, None, True)
        inv.issued_at = (o.released_at or ago(1)) - timedelta(hours=2)
        invoices.append(inv)
        total = bs.money(inv.total)
        if k % 5 == 4:
            continue                                                                  # unpaid
        pay = total if k % 4 else bs.money(total / 2)                                 # every fourth one is part-paid
        method = RNG.choice(["cash", "upi", "upi", "card"])
        p, _ = await bs.add_payment(db, org.id, inv.id, rec, pay, method, "UPI-" + secrets.token_hex(3).upper() if method == "upi" else None, None)
        p.received_at = inv.issued_at + timedelta(hours=1)
    await db.flush()
    await bs.add_refund(db, org.id, invoices[0].id, admin, 50, "cash", "Rounding adjustment agreed with the patient (sample)")
    voided = await bs.create_invoice(db, reception_org, patients[5][0].id, rec, [], [], [{"description": "Sample entry made in error", "amount": "100"}], 0, None, None, True)
    await bs.void_invoice(db, org.id, voided.id, admin, "Entered for the wrong patient (sample)")

    # an analyser, its code map and two inbox messages
    key = "mti_" + secrets.token_urlsafe(32)
    inst = Instrument(organization_id=org.id, name="Sample 3-part Haematology Analyser", vendor_model="Demo model", protocol="hl7", api_key_hash=hashlib.sha256(key.encode()).hexdigest(),
                      key_prefix=key[:10], created_by=admin.id, last_seen_at=ago(hours=1))
    db.add(inst)
    await db.flush()
    for code, analyte in (("WBC", "WBC"), ("HGB", "HGB"), ("PLT", "PLT")):
        db.add(InstrumentCode(instrument_id=inst.id, instrument_code=code, analyte_code=analyte))
    hl7 = "MSH|^~\\&|DEMO|LAB|MT|MT|20261110||ORU^R01|D{n}|P|2.3\nOBR|1||{acc}|CBC\nOBX|1|NM|WBC^WBC||7.2|10*3/uL|||||F\nOBX|2|NM|HGB^Hb||13.1|g/dL|||||F"
    if analyser_order:
        raw = hl7.format(n=1, acc=analyser_order.accession_no)
        db.add(InstrumentMessage(organization_id=org.id, instrument_id=inst.id, protocol="hl7", raw=raw, raw_hash=hashlib.sha256(raw.encode()).hexdigest(), status="applied",
                                 accession_no=analyser_order.accession_no, order_id=analyser_order.id, detail={"applied": ["WBC", "HGB"], "unmapped": [], "skipped": []}, received_at=ago(hours=3)))
    raw = hl7.format(n=2, acc="DEMO-000000-0000")
    db.add(InstrumentMessage(organization_id=org.id, instrument_id=inst.id, protocol="hl7", raw=raw, raw_hash=hashlib.sha256(raw.encode()).hexdigest(), status="unmatched",
                             accession_no="DEMO-000000-0000", error="No order has sample number DEMO-000000-0000.", detail={"skipped": []}, received_at=ago(hours=2)))

    # a few messages, and one patient who has asked for their data to be erased
    for k in range(6):
        p, u = patients[(k * 3) % len(patients)]
        db.add(Notification(organization_id=org.id, user_id=u.id, channel="sms" if u.phone else "email", to_addr=u.phone or u.email, template="report_ready",
                            status="sent" if k % 3 else "failed", error=None if k % 3 else "Provider not configured (sample)", created_at=ago(RNG.uniform(0.1, 6))))
    p, u = patients[7]
    db.add(ErasureRequest(organization_id=org.id, patient_id=p.id, requested_by=u.id, reason="Sample request: I no longer use this lab.", status="pending", created_at=ago(2)))
    await db.commit()
    return {"credentials": creds, "instrument_key": key, "patients": len(patients), "lab_orders": len(plan), "scans": len(img_plan), "invoices": len(invoices) + 1}


async def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="MediTwin demo data")
    ap.add_argument("command", choices=("seed", "wipe"))
    ap.add_argument("--reset", action="store_true", help="with seed: remove an existing demo laboratory first")
    a = ap.parse_args(argv)
    if settings.ENVIRONMENT == "production" and os.environ.get("ALLOW_DEMO_IN_PRODUCTION") != "1":
        print("REFUSING: this is a production environment. Demo data belongs on a separate demo server (set ALLOW_DEMO_IN_PRODUCTION=1 there).")
        return 3
    async with AsyncSessionLocal() as db:
        exists = (await db.execute(select(Organization.id).where(Organization.slug == SLUG))).scalar_one_or_none() is not None
        if a.command == "wipe":
            print("Demo laboratory removed." if await wipe(db) else "There is no demo laboratory.")
            return 0
        if exists:
            if not a.reset:
                print("The demo laboratory already exists. Use 'seed --reset' to rebuild it, or 'wipe' to remove it.")
                return 2
            await wipe(db)
    async with AsyncSessionLocal() as db:
        out = await seed(db)
    print(f"\nDemo laboratory ready: {out['patients']} patients, {out['lab_orders']} lab orders, {out['scans']} scans, {out['invoices']} invoices.\nSign in at your MediTwin address (not as your real admin):\n")
    for key, (email, pw) in out["credentials"].items():
        print(f"  {key:<11} {email:<34} {pw}")
    print(f"\n  analyser key (for a bridge demo, shown once): {out['instrument_key']}\n\nRemove it all later with:  python -m app.demo_data wipe")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
