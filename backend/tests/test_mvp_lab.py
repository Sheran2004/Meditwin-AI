"""MVP lab features: sample identity + barcode, amendments, printable report, public verification, lab settings, multi-lab isolation."""
import fitz

from tests.conftest import PW, _email, hdr, login

API = "/api/v1"
def _png(w=240, h=80) -> bytes:
    import io
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).line([(10, 60), (80, 20), (140, 55), (220, 15)], fill=(20, 30, 90, 255), width=4)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


PNG_1PX = _png()


def _new_order(client, staff, patient, panels=("CBC",)):
    r = client.post(f"{API}/lab/orders", json={"patient_id": patient["id"], "panels": list(panels)}, headers=staff["reception"])
    assert r.status_code == 201, r.text
    return r.json()["id"], r.json()["accession_no"]


def _ready(client, staff, oid, acc):
    assert client.post(f"{API}/lab/orders/{oid}/collect", json={"confirm_name": "Asha Verma", "confirm_dob": "1985-03-10"}, headers=staff["lab_tech"]).status_code == 200
    assert client.post(f"{API}/lab/orders/{oid}/scan", json={"accession_no": acc}, headers=staff["lab_tech"]).status_code == 200


def _release(client, staff, oid, values=((("HGB", 10.5)),), ack=False):
    r = client.put(f"{API}/lab/orders/{oid}/results", json={"results": [{"code": c, "value": v, "unit": "g/dL"} for c, v in values]}, headers=staff["lab_tech"])
    assert r.status_code == 200, r.text
    r = client.post(f"{API}/lab/orders/{oid}/release", json={"summary": "Mildly low haemoglobin.", "acknowledge_critical": ack}, headers=staff["lab_tech"])
    assert r.status_code == 200, r.text
    return r.json()


def _pdf_text(data: bytes) -> str:
    doc = fitz.open(stream=data, filetype="pdf")
    return "\n".join(p.get_text() for p in doc)


def test_accession_numbers_are_unique_and_formatted(client, staff, patient):
    a = _new_order(client, staff, patient)[1]
    b = _new_order(client, staff, patient)[1]
    assert a != b and a.startswith("LAB-") and len(a.split("-")) == 3


def test_identity_check_blocks_wrong_patient_and_is_audited(client, staff, patient, admin):
    oid, acc = _new_order(client, staff, patient)
    lt = staff["lab_tech"]
    bad_name = client.post(f"{API}/lab/orders/{oid}/collect", json={"confirm_name": "Someone Else", "confirm_dob": "1985-03-10"}, headers=lt)
    bad_dob = client.post(f"{API}/lab/orders/{oid}/collect", json={"confirm_name": "Asha Verma", "confirm_dob": "1990-01-01"}, headers=lt)
    no_dob = client.post(f"{API}/lab/orders/{oid}/collect", json={"confirm_name": "Asha Verma"}, headers=lt)
    assert bad_name.status_code == bad_dob.status_code == no_dob.status_code == 422
    assert any(r["action"] == "lab.identity_mismatch" for r in client.get(f"{API}/admin/audit?action=lab.identity", headers=admin).json())
    ok = client.post(f"{API}/lab/orders/{oid}/collect", json={"confirm_name": "  asha   VERMA ", "confirm_dob": "1985-03-10"}, headers=lt)
    assert ok.status_code == 200 and ok.json()["status"] == "collected"
    assert client.post(f"{API}/lab/orders/{oid}/collect", json={"confirm_name": "Asha Verma", "confirm_dob": "1985-03-10"}, headers=lt).status_code == 409


def test_results_need_the_right_barcode_first(client, staff, patient):
    oid, acc = _new_order(client, staff, patient)
    lt = staff["lab_tech"]
    row = [{"code": "HGB", "value": 12.0, "unit": "g/dL"}]
    assert client.post(f"{API}/lab/orders/{oid}/scan", json={"accession_no": acc}, headers=lt).status_code == 409          # not collected yet
    client.post(f"{API}/lab/orders/{oid}/collect", json={"confirm_name": "Asha Verma", "confirm_dob": "1985-03-10"}, headers=lt)
    assert client.put(f"{API}/lab/orders/{oid}/results", json={"results": row}, headers=lt).status_code == 409             # not scanned
    other = _new_order(client, staff, patient)[1]
    assert client.post(f"{API}/lab/orders/{oid}/scan", json={"accession_no": other}, headers=lt).status_code == 422        # someone else's tube
    assert client.post(f"{API}/lab/orders/{oid}/scan", json={"accession_no": acc.lower()}, headers=lt).status_code == 200
    assert client.put(f"{API}/lab/orders/{oid}/results", json={"results": row}, headers=lt).status_code == 200


def test_tube_label_is_a_barcode_svg(client, staff, patient):
    oid, acc = _new_order(client, staff, patient)
    r = client.get(f"{API}/lab/orders/{oid}/label.svg", headers=staff["reception"])
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml") and acc in r.text and "Asha Verma" in r.text
    assert client.get(f"{API}/lab/orders/{oid}/label.svg", headers=patient["h"]).status_code == 403


def test_amendment_keeps_history_and_patient_sees_correction_state(client, staff, patient):
    oid, acc = _new_order(client, staff, patient)
    _ready(client, staff, oid, acc)
    lt = staff["lab_tech"]
    assert client.post(f"{API}/lab/orders/{oid}/amend", json={"reason": "typo in value, correcting"}, headers=lt).status_code == 409     # not released yet
    _release(client, staff, oid, (("HGB", 10.5),))
    assert client.post(f"{API}/lab/orders/{oid}/amend", json={"reason": "short"}, headers=lt).status_code == 422
    assert client.post(f"{API}/lab/orders/{oid}/amend", json={"reason": "Analyser value was mis-typed"}, headers=staff["nurse"]).status_code == 403
    r = client.post(f"{API}/lab/orders/{oid}/amend", json={"reason": "Analyser value was mis-typed"}, headers=lt)
    assert r.status_code == 200 and r.json()["status"] == "in_review" and r.json()["version"] == 2
    mine = next(o for o in client.get(f"{API}/patients/{patient['id']}/lab/orders", headers=patient["h"]).json() if o["id"] == oid)
    assert mine["results"] is None and mine["version"] == 2 and mine["status"] == "in_review"       # values are withdrawn while corrected
    rid = client.get(f"{API}/lab/orders/{oid}", headers=lt).json()["results"][0]["id"]
    assert client.patch(f"{API}/lab/orders/{oid}/results/{rid}", json={"value": 12.8}, headers=lt).status_code == 200
    v2 = client.post(f"{API}/lab/orders/{oid}/release", json={"summary": "Within range."}, headers=lt).json()
    assert v2["version"] == 2 and v2["explanation"]["amended"] is True and v2["explanation"]["amend_reason"] == "Analyser value was mis-typed"
    revs = client.get(f"{API}/lab/orders/{oid}/revisions", headers=lt).json()
    assert len(revs) == 1 and revs[0]["version"] == 1 and revs[0]["snapshot"]["results"][0]["value"] == 10.5     # the original is still on record


def test_printable_report_and_public_verification(client, staff, patient, admin):
    # lab letterhead
    r = client.patch(f"{API}/org", json={"name": "Sunrise Diagnostics", "address": "12 MG Road, Noida", "phone": "0120-1234567", "accreditation": "NABL MC-0000 (example)",
                                          "signatory_name": "Dr. R. Mehta", "signatory_title": "Consultant Pathologist"}, headers=admin)
    assert r.status_code == 200 and r.json()["name"] == "Sunrise Diagnostics"
    assert client.patch(f"{API}/org", json={"name": "Hacked Lab"}, headers=staff["reception"]).status_code == 403
    assert client.post(f"{API}/org/signature", files={"file": ("s.png", b"MZ\x90\x00" + b"0" * 50, "image/png")}, headers=admin).status_code == 415
    broken = PNG_1PX[:40]                                                                       # starts like a PNG but is cut off
    assert client.post(f"{API}/org/signature", files={"file": ("s.png", broken, "image/png")}, headers=admin).status_code == 422
    assert client.post(f"{API}/org/signature", files={"file": ("s.png", PNG_1PX, "image/png")}, headers=admin).json()["has_signature"] is True

    oid, acc = _new_order(client, staff, patient, ("CBC", "KFT"))
    _ready(client, staff, oid, acc)
    lt = staff["lab_tech"]
    client.put(f"{API}/lab/orders/{oid}/results", json={"results": [{"code": "HGB", "value": 6.5, "unit": "g/dL"}, {"code": "CREAT", "value": 1.9, "unit": "mg/dL"}]}, headers=lt)
    # before release: patient cannot print; lab can preview a watermarked draft
    assert client.get(f"{API}/lab/orders/{oid}/report.pdf", headers=patient["h"]).status_code == 403
    assert client.get(f"{API}/lab/orders/{oid}/report.pdf", headers=lt).status_code == 409
    draft = client.get(f"{API}/lab/orders/{oid}/report.pdf?draft=true", headers=lt)
    assert draft.status_code == 200 and "DRAFT" in _pdf_text(draft.content)
    assert client.post(f"{API}/lab/orders/{oid}/release", json={"summary": "Low haemoglobin; kidney value raised.", "acknowledge_critical": True}, headers=lt).status_code == 200

    pdf = client.get(f"{API}/lab/orders/{oid}/report.pdf", headers=patient["h"])
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-" and pdf.headers["cache-control"] == "no-store"
    text = _pdf_text(pdf.content)
    for needle in ("Sunrise Diagnostics", "NABL MC-0000", acc, "Asha Verma", "Haemoglobin", "6.5", "Dr. R. Mehta", "Consultant Pathologist", "Scan to verify", "eGFR"):
        assert needle in text, needle
    doc = fitz.open(stream=pdf.content, filetype="pdf")
    assert len(doc[0].get_images()) >= 2                                   # QR code and signature
    assert client.get(f"{API}/lab/orders/{oid}/report.pdf", headers=staff["reception"]).status_code == 403

    # public verification: no login, no values
    from app.services.report_pdf import verify_code
    code = verify_code(oid, 1)
    v = client.get(f"{API}/public/verify/{oid}/{code}")
    assert v.status_code == 200 and v.json()["state"] == "current" and v.json()["patient_initials"] == "A. V." and "Verma" not in v.text and "Haemoglobin" not in v.text and "g/dL" not in v.text
    assert client.get(f"{API}/public/verify/{oid}/{'0' * 20}").status_code == 404
    # after an amendment the old printout is flagged
    client.post(f"{API}/lab/orders/{oid}/amend", json={"reason": "Corrected after re-run of sample"}, headers=lt)
    assert client.get(f"{API}/public/verify/{oid}/{code}").json()["state"] == "under_correction"
    rid = client.get(f"{API}/lab/orders/{oid}", headers=lt).json()["results"][0]["id"]
    client.patch(f"{API}/lab/orders/{oid}/results/{rid}", json={"value": 7.1}, headers=lt)
    client.post(f"{API}/lab/orders/{oid}/release", json={"acknowledge_critical": True}, headers=lt)
    assert client.get(f"{API}/public/verify/{oid}/{code}").json()["state"] == "superseded"
    assert client.get(f"{API}/public/verify/{oid}/{verify_code(oid, 2)}").json()["state"] == "current"
    amended = _pdf_text(client.get(f"{API}/lab/orders/{oid}/report.pdf", headers=patient["h"]).content)
    assert "AMENDED" in amended and "Corrected after re-run of sample" in amended


def test_labs_are_isolated_from_each_other(client, staff, patient, admin):
    slug = "lab-b-" + _email("x").split("-")[1][:6]
    admin_email = _email("labb")
    assert client.post(f"{API}/platform/orgs", json={"name": "Lab B", "slug": slug, "admin_email": admin_email, "admin_name": "Lab B Admin"}, headers=staff["nurse"]).status_code == 403
    r = client.post(f"{API}/platform/orgs", json={"name": "Lab B", "slug": slug, "admin_email": admin_email, "admin_name": "Lab B Admin"}, headers=admin)
    assert r.status_code == 201, r.text
    assert client.post(f"{API}/platform/orgs", json={"name": "Lab B again", "slug": slug, "admin_email": _email(), "admin_name": "X Y"}, headers=admin).status_code == 409
    temp = r.json()["temporary_password"]
    t = login(client, admin_email, temp)
    assert client.post(f"{API}/auth/change-password", json={"current_password": temp, "new_password": PW}, headers=hdr(t)).status_code == 204
    b_admin = hdr(login(client, admin_email))
    assert client.get(f"{API}/platform/orgs", headers=b_admin).status_code == 403                 # an ordinary lab admin cannot manage labs

    # public sign-up must name a lab once there is more than one
    assert client.post(f"{API}/auth/register", json={"email": _email(), "password": PW, "full_name": "No Lab"}).status_code == 422
    assert client.post(f"{API}/auth/register", json={"email": _email(), "password": PW, "full_name": "Bad Lab", "lab": "does-not-exist"}).status_code == 404
    pe = _email("bpat")
    assert client.post(f"{API}/auth/register", json={"email": pe, "password": PW, "full_name": "Bela Patient", "lab": slug}).status_code == 201
    b_pat = hdr(login(client, pe))
    bp = client.post(f"{API}/patients", json={"gender": "female", "date_of_birth": "1990-05-05"}, headers=b_pat).json()
    b_order = client.post(f"{API}/lab/orders", json={"patient_id": bp["id"], "panels": ["CBC"]}, headers=b_admin).json()

    # lab A cannot see or touch lab B's patient, order or users
    lt = staff["lab_tech"]
    assert client.get(f"{API}/patients/{bp['id']}", headers=staff["nurse"]).status_code == 404
    assert client.get(f"{API}/patients/{bp['id']}/lab/orders", headers=staff["nurse"]).status_code == 404
    assert client.get(f"{API}/lab/orders/{b_order['id']}", headers=lt).status_code == 404
    assert client.post(f"{API}/lab/orders/{b_order['id']}/scan", json={"accession_no": b_order["accession_no"]}, headers=lt).status_code == 404
    assert client.get(f"{API}/lab/orders/{b_order['id']}/report.pdf?draft=true", headers=lt).status_code == 404
    assert b_order["id"] not in [o["id"] for o in client.get(f"{API}/lab/orders", headers=lt).json()]
    assert all(p["id"] != bp["id"] for p in client.get(f"{API}/patients?q=Bela", headers=staff["reception"]).json())
    assert client.post(f"{API}/lab/orders", json={"patient_id": bp["id"], "panels": ["CBC"]}, headers=staff["reception"]).status_code == 404
    # and the other way round
    assert client.get(f"{API}/patients/{patient['id']}", headers=b_admin).status_code == 404
    assert all(u["email"] != staff_email for u in client.get(f"{API}/admin/users", headers=b_admin).json() for staff_email in [_email("never")])
    assert len(client.get(f"{API}/admin/users", headers=b_admin).json()) == 2                      # only Lab B's own admin and patient
    ov = client.get(f"{API}/analytics/overview", headers=b_admin).json()
    assert ov["people"]["patients"] == 1 and sum(ov["lab"]["orders_by_status"].values()) == 1
    # disabling a lab locks its people out
    oid = client.get(f"{API}/platform/orgs", headers=admin).json()
    b_id = next(o["id"] for o in oid if o["slug"] == slug)
    assert client.patch(f"{API}/platform/orgs/{b_id}", json={"is_active": False}, headers=admin).status_code == 200
    assert client.post(f"{API}/auth/login", json={"email": admin_email, "password": PW}).status_code == 401
