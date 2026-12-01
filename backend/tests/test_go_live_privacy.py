"""Patient data export and erasure (DPDP rights): what is exported, what is withheld, who may ask, and what an erasure really removes."""
import io
import json
import zipfile

from app.services import mfa, storage
from tests.conftest import PW, _email, hdr, login, run_sql

API = "/api/v1"


def _fresh_patient(client, staff, name="Meera Nair"):
    email = _email("priv")
    r = client.post(f"{API}/patients/register", headers=staff["reception"], json={"email": email, "full_name": name, "date_of_birth": "1990-06-01", "gender": "female",
                                                                                     "ai_consent": True, "consent_method": "verbal", "phone": "+919811112222", "notify_sms": True})
    assert r.status_code == 201, r.text
    b = r.json()
    t = login(client, email, b["temporary_password"])
    client.post(f"{API}/auth/change-password", json={"current_password": b["temporary_password"], "new_password": PW}, headers=hdr(t))
    return {"id": b["patient"]["id"], "email": email, "name": name, "h": hdr(login(client, email))}


def _release_lab(client, staff, p, value=12.5):
    r = client.post(f"{API}/lab/orders", json={"patient_id": p["id"], "panels": ["CBC"], "referring_doctor": "Dr. K. Rao"}, headers=staff["reception"]).json()
    client.post(f"{API}/lab/orders/{r['id']}/collect", json={"confirm_name": p["name"], "confirm_dob": "1990-06-01"}, headers=staff["lab_tech"])
    client.post(f"{API}/lab/orders/{r['id']}/scan", json={"accession_no": r["accession_no"]}, headers=staff["lab_tech"])
    client.put(f"{API}/lab/orders/{r['id']}/results", json={"results": [{"code": "HGB", "value": value, "unit": "g/dL"}]}, headers=staff["lab_tech"])
    assert client.post(f"{API}/lab/orders/{r['id']}/release", json={"summary": "All fine."}, headers=staff["lab_tech"]).status_code == 200
    return r


def _zip(resp):
    assert resp.status_code == 200, resp.text
    z = zipfile.ZipFile(io.BytesIO(resp.content))
    return z, json.loads(z.read("data.json"))


def test_export_contains_my_data_only_and_withholds_unreleased_results(client, admin, staff):
    me, other = _fresh_patient(client, staff), _fresh_patient(client, staff, "Other Person")
    done = _release_lab(client, staff, me)
    other_done = _release_lab(client, staff, other)
    pending = client.post(f"{API}/lab/orders", json={"patient_id": me["id"], "panels": ["KFT"]}, headers=staff["reception"]).json()
    client.post(f"{API}/lab/orders/{pending['id']}/collect", json={"confirm_name": me["name"], "confirm_dob": "1990-06-01"}, headers=staff["lab_tech"])
    client.post(f"{API}/lab/orders/{pending['id']}/scan", json={"accession_no": pending["accession_no"]}, headers=staff["lab_tech"])
    client.put(f"{API}/lab/orders/{pending['id']}/results", json={"results": [{"code": "CREAT", "value": 8.88, "unit": "mg/dL"}]}, headers=staff["lab_tech"])     # entered, not released
    client.post(f"{API}/patients/{me['id']}/vitals", json={"heart_rate": 80, "spo2": 98}, headers=staff["nurse"])
    inv = client.post(f"{API}/billing/invoices", json={"patient_id": me["id"], "extra_lines": [{"description": "Consultation desk fee", "amount": "50"}]}, headers=staff["reception"]).json()

    url = f"{API}/privacy/export"
    assert client.post(url, json={}, headers=me["h"]).status_code == 422
    assert client.post(url, json={"password": "Wrong-Pass-1"}, headers=me["h"]).status_code == 400
    assert client.post(url, json={"password": PW}, headers=staff["nurse"]).status_code == 403                      # staff use the administrator route
    z, data = _zip(client.post(url, json={"password": PW}, headers=me["h"]))
    names = z.namelist()
    assert {"README.txt", "data.json", f"lab_reports/{done['accession_no']}.pdf"} <= set(names)
    assert z.read(f"lab_reports/{done['accession_no']}.pdf")[:5] == b"%PDF-"
    assert data["account"]["name"] == "Meera Nair" and data["profile"]["date_of_birth"] == "1990-06-01" and data["consent"]["ai_assistance"] is True
    released = [o for o in data["lab_tests"] if o["status"] == "released"][0]
    assert released["results"][0]["value"] == 12.5 and released["referring_doctor"] == "Dr. K. Rao"
    waiting = [o for o in data["lab_tests"] if o["status"] != "released"][0]
    assert "results" not in waiting and "still in progress" in waiting["note"] and "8.88" not in z.read("data.json").decode()      # nothing unverified leaks out
    assert len(data["vitals"]) == 1 and data["invoices"][0]["invoice_no"] == inv["invoice_no"] and data["invoices"][0]["lines"][0]["description"] == "Consultation desk fee"
    assert other_done["accession_no"] not in z.read("data.json").decode() and "Other Person" not in z.read("data.json").decode()
    log = data["who_accessed_your_records"]
    assert log and all(set(e) == {"at", "action", "record_type", "by_role"} for e in log) and {"lab_tech", "reception"} & {e["by_role"] for e in log}
    assert "Test lab_tech" not in json.dumps(log) and "Test reception" not in json.dumps(log)                          # the access log names roles, not staff members

    # an administrator can prepare it on request, with their own password; reception cannot
    assert client.post(f"{API}/admin/patients/{me['id']}/export", json={"password": PW}, headers=staff["reception"]).status_code == 403
    assert client.post(f"{API}/admin/patients/{me['id']}/export", json={"password": "Wrong-Pass-1"}, headers=admin).status_code == 400
    assert client.post(f"{API}/admin/patients/{me['id']}/export", json={"password": PW}, headers=admin).status_code == 200
    log = {r["action"] for r in client.get(f"{API}/admin/audit?action=privacy.&limit=50", headers=admin).json()}
    assert {"privacy.export", "privacy.export_on_behalf"} <= log


def test_export_is_rate_limited_and_asks_for_the_authenticator_code(client, staff):
    me = _fresh_patient(client, staff)
    ok = [client.post(f"{API}/privacy/export", json={"password": PW}, headers=me["h"]).status_code for _ in range(3)]
    assert ok == [200, 200, 200] and client.post(f"{API}/privacy/export", json={"password": PW}, headers=me["h"]).status_code == 429

    safe = _fresh_patient(client, staff)
    s = client.post(f"{API}/auth/mfa/setup", json={"password": PW}, headers=safe["h"]).json()
    client.post(f"{API}/auth/mfa/enable", json={"code": mfa.totp_now(s["secret"])}, headers=safe["h"])
    r = client.post(f"{API}/privacy/export", json={"password": PW}, headers=safe["h"])
    assert r.status_code == 400 and "code" in r.json()["detail"]
    assert client.post(f"{API}/privacy/export", json={"password": PW, "code": "000000"}, headers=safe["h"]).status_code == 400


def test_erasure_request_flow_reject_and_close_account(client, admin, staff):
    me = _fresh_patient(client, staff)
    _release_lab(client, staff, me)
    url = f"{API}/privacy/erasure-requests"
    assert client.post(url, json={"password": "Wrong-Pass-1"}, headers=me["h"]).status_code == 400
    r = client.post(url, json={"password": PW, "reason": "I no longer use this lab"}, headers=me["h"])
    assert r.status_code == 201 and r.json()["status"] == "pending" and "years" in r.json()["what_happens_next"]
    assert client.post(url, json={"password": PW}, headers=me["h"]).status_code == 409                              # one open request at a time
    assert client.get(f"{url}/mine", headers=me["h"]).json()[0]["status"] == "pending"

    listing = client.get(f"{API}/admin/privacy/requests?state=pending", headers=admin).json()
    mine = next(x for x in listing if x["patient_id"] == me["id"])
    assert mine["patient_name"] == "Meera Nair" and mine["retention"]["can_erase"] is False and mine["retention"]["clinical_records"]["lab_reports"] == 1
    assert client.get(f"{API}/admin/privacy/requests", headers=staff["reception"]).status_code == 403
    decide = f"{API}/admin/privacy/requests/{mine['id']}/decide"
    assert client.post(decide, json={"action": "erase", "note": "erase everything"}, headers=staff["reception"]).status_code == 403
    assert client.post(decide, json={"action": "erase", "note": "erase everything"}, headers=admin).status_code == 409          # still inside the retention period
    assert client.post(decide, json={"action": "erase", "note": "x"}, headers=admin).status_code == 422                          # a note is required

    closed = client.post(decide, json={"action": "close_account", "note": "Closed at the patient's request"}, headers=admin)
    assert closed.status_code == 200 and closed.json()["status"] == "partial"
    assert client.post(f"{API}/auth/login", json={"email": me["email"], "password": PW}).status_code == 401                         # cannot sign in any more
    assert client.get(f"{API}/auth/me", headers=me["h"]).status_code == 401                                                       # and old sessions are gone
    detail = [o for o in client.get(f"{API}/patients/{me['id']}/lab/orders", headers=staff["lab_tech"]).json() if o["status"] == "released"]
    assert len(detail) == 1 and detail[0]["results"]                                                                                # the lab keeps its legally required record
    row = next(u for u in client.get(f"{API}/admin/users?q=closed-", headers=admin).json() if u["email"].startswith("closed-"))
    assert row["email"].endswith("@invalid.invalid")
    assert client.post(decide, json={"action": "close_account", "note": "again please"}, headers=admin).status_code == 409

    # a second patient: rejected with a reason, who sees it
    other = _fresh_patient(client, staff)
    client.post(url, json={"password": PW}, headers=other["h"])
    rid = next(x for x in client.get(f"{API}/admin/privacy/requests?state=pending", headers=admin).json() if x["patient_id"] == other["id"])["id"]
    assert client.post(f"{API}/admin/privacy/requests/{rid}/decide", json={"action": "reject", "note": "Needed for an open insurance claim"}, headers=admin).json()["status"] == "rejected"
    seen = client.get(f"{url}/mine", headers=other["h"]).json()[0]
    assert seen["status"] == "rejected" and "insurance" in seen["decision_note"] and client.get(f"{API}/auth/me", headers=other["h"]).status_code == 200
    assert {"privacy.erasure_request", "privacy.close_account", "privacy.reject"} <= {r["action"] for r in client.get(f"{API}/admin/audit?action=privacy.&limit=80", headers=admin).json()}


def test_full_erasure_after_the_retention_period_keeps_only_invoices(client, admin, staff):
    me = _fresh_patient(client, staff, "Priya Menon")
    done = _release_lab(client, staff, me)
    client.post(f"{API}/patients/{me['id']}/vitals", json={"heart_rate": 80, "spo2": 98}, headers=staff["nurse"])
    inv = client.post(f"{API}/billing/invoices", json={"patient_id": me["id"], "lab_order_ids": [done["id"]], "confirm_unpriced": True}, headers=staff["reception"]).json()
    on_behalf = client.post(f"{API}/admin/patients/{me['id']}/erasure-requests", json={"note": "Asked at the front desk, form signed"}, headers=admin)
    assert on_behalf.status_code == 201 and "front desk" in on_behalf.json()["reason"]
    assert client.post(f"{API}/admin/patients/{me['id']}/erasure-requests", json={"note": "second try for the same"}, headers=admin).status_code == 409
    decide = f"{API}/admin/privacy/requests/{on_behalf.json()['id']}/decide"
    blocked = client.post(decide, json={"action": "erase", "note": "retention is over"}, headers=admin)
    assert blocked.status_code == 409 and "must be kept until" in blocked.json()["detail"]

    # five years pass
    run_sql(f"UPDATE lab_orders SET released_at = now() - interval '6 years' WHERE patient_id = '{me['id']}'")
    run_sql(f"UPDATE vitals SET recorded_at = now() - interval '6 years' WHERE patient_id = '{me['id']}'")
    done_resp = client.post(decide, json={"action": "erase", "note": "Retention period over, erased as asked"}, headers=admin)
    assert done_resp.status_code == 200 and done_resp.json()["status"] == "erased" and done_resp.json()["done"]["lab_orders"] == 1 and done_resp.json()["done"]["vitals"] == 1
    assert client.get(f"{API}/lab/orders/{done['id']}", headers=staff["lab_tech"]).status_code == 404                         # the clinical record is gone
    assert client.get(f"{API}/patients/{me['id']}", headers=staff["nurse"]).status_code == 404
    assert client.post(f"{API}/auth/login", json={"email": me["email"], "password": PW}).status_code == 401
    kept = client.get(f"{API}/billing/invoices/{inv['id']}", headers=staff["reception"])
    assert kept.status_code == 200 and kept.json()["patient_name"] == "Erased patient" and kept.json()["invoice_no"] == inv["invoice_no"]     # financial record stays, anonymised
    assert "Priya" not in kept.text
    assert client.post(decide, json={"action": "erase", "note": "once more please"}, headers=admin).status_code == 409


def test_a_labs_privacy_requests_are_private_to_it_and_the_notice_is_public(client, admin, staff):
    me = _fresh_patient(client, staff)
    client.post(f"{API}/privacy/erasure-requests", json={"password": PW}, headers=me["h"])
    rid = next(x for x in client.get(f"{API}/admin/privacy/requests", headers=admin).json() if x["patient_id"] == me["id"])["id"]
    slug, adm = "priv-" + _email("x").split("-")[1][:6], _email("privb")
    made = client.post(f"{API}/platform/orgs", json={"name": "Privacy Lab B", "slug": slug, "admin_email": adm, "admin_name": "B Admin"}, headers=admin).json()
    t = login(client, adm, made["temporary_password"])
    client.post(f"{API}/auth/change-password", json={"current_password": made["temporary_password"], "new_password": PW}, headers=hdr(t))
    b = hdr(login(client, adm))
    assert client.post(f"{API}/admin/privacy/requests/{rid}/decide", json={"action": "reject", "note": "not yours to decide"}, headers=b).status_code == 404
    assert client.post(f"{API}/admin/patients/{me['id']}/export", json={"password": PW}, headers=b).status_code == 404
    assert rid not in [x["id"] for x in client.get(f"{API}/admin/privacy/requests", headers=b).json()]

    client.patch(f"{API}/org", json={"grievance_officer_name": "Mr. A. Kumar", "grievance_officer_email": "privacy@lab.example", "retention_years": 7}, headers=admin)
    n = client.get(f"{API}/public/privacy-notice?lab={slug}")
    assert n.status_code == 200 and n.json()["laboratory"] == "Privacy Lab B" and n.json()["grievance_officer"]["name"] is None
    d = client.get(f"{API}/public/privacy-notice?lab=default").json()
    assert d["grievance_officer"] == {"name": "Mr. A. Kumar", "email": "privacy@lab.example"} and d["retention_years"] == 7 and len(d["rights"]) >= 4
    assert client.get(f"{API}/public/privacy-notice?lab=nope").status_code == 404
    client.patch(f"{API}/org", json={"retention_years": 5}, headers=admin)
    assert client.patch(f"{API}/org", json={"retention_years": 0}, headers=admin).status_code == 422


def test_stored_file_deletion_never_leaves_the_storage_folder(tmp_path):
    rel = storage.save_encrypted("reports", b"%PDF-1.4 hello")
    assert storage.load_decrypted(rel) == b"%PDF-1.4 hello"
    assert storage.delete_file(rel) is True and storage.delete_file(rel) is False and storage.delete_file(None) is False
    outside = tmp_path / "keep.txt"
    outside.write_text("keep me")
    assert storage.delete_file("../../../../" + str(outside).lstrip("/")) is False and outside.exists()
