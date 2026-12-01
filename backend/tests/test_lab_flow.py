"""Blood-test workflow: order -> results -> rules flag -> human verification -> release -> patient view."""
from app.ai import groq_client
from tests.conftest import make_pdf

API = "/api/v1"


def _order(client, staff, patient, panels=("CBC",), ready=True):
    """Creates an order; with ready=True it is also collected (identity check) and its barcode scanned, as in real use."""
    r = client.post(f"{API}/lab/orders", json={"patient_id": patient["id"], "panels": list(panels)}, headers=staff["reception"])
    assert r.status_code == 201, r.text
    oid, acc = r.json()["id"], r.json()["accession_no"]
    if ready:
        c = client.post(f"{API}/lab/orders/{oid}/collect", json={"confirm_name": "Asha Verma", "confirm_dob": "1985-03-10"}, headers=staff["lab_tech"])
        assert c.status_code == 200, c.text
        sc = client.post(f"{API}/lab/orders/{oid}/scan", json={"accession_no": acc}, headers=staff["lab_tech"])
        assert sc.status_code == 200, sc.text
    return oid


def _enter(client, staff, oid, results):
    return client.put(f"{API}/lab/orders/{oid}/results", json={"results": results}, headers=staff["lab_tech"])


def test_full_flow_with_critical_value(client, staff, patient):
    oid = _order(client, staff, patient)
    # before results exist the patient sees the order but no values
    mine = client.get(f"{API}/patients/{patient['id']}/lab/orders", headers=patient["h"]).json()
    assert mine[0]["results"] is None

    r = _enter(client, staff, oid, [{"code": "HGB", "value": 6.5, "unit": "g/dL"}, {"code": "WBC", "value": 7500, "unit": "/cumm"}])
    assert r.status_code == 200, r.text
    res = {x["code"]: x for x in r.json()["results"]}
    assert res["HGB"]["flag"] == "critical_low" and r.json()["has_critical"] is True
    assert res["WBC"]["value"] == 7.5 and res["WBC"]["flag"] == "normal"           # unit converted by rules

    # release needs explicit acknowledgement of the critical value
    assert client.post(f"{API}/lab/orders/{oid}/release", json={}, headers=staff["lab_tech"]).status_code == 422
    # the patient still cannot see anything — not released
    assert client.get(f"{API}/patients/{patient['id']}/lab/orders", headers=patient["h"]).json()[0]["results"] is None
    r = client.post(f"{API}/lab/orders/{oid}/release", json={"acknowledge_critical": True}, headers=staff["lab_tech"])
    assert r.status_code == 200 and r.json()["status"] == "released"
    mine = client.get(f"{API}/patients/{patient['id']}/lab/orders", headers=patient["h"]).json()[0]
    assert mine["results"] and mine["explanation"]["approved_by"] and mine["explanation"]["ai_assisted"] is False
    # released orders are immutable
    assert _enter(client, staff, oid, [{"code": "HGB", "value": 12, "unit": "g/dL"}]).status_code == 409
    # a critical release leaves an alert trail
    alerts = client.get(f"{API}/patients/{patient['id']}/vitals/alerts", headers=staff["nurse"]).json()
    assert any(a["trigger_vital"] == "lab_critical" for a in alerts)


def test_delta_check_and_implausible_values(client, staff, patient):
    o1 = _order(client, staff, patient)
    _enter(client, staff, o1, [{"code": "HGB", "value": 6.5, "unit": "g/dL"}])
    o2 = _order(client, staff, patient)
    r = _enter(client, staff, o2, [{"code": "HGB", "value": 12.0, "unit": "g/dL"}])
    assert r.json()["results"][0]["delta"]["flagged"] is True                     # +85% vs previous result
    o3 = _order(client, staff, patient)
    r = _enter(client, staff, o3, [{"code": "HGB", "value": 95, "unit": "g/dL"}])  # typo: 9.5 typed as 95
    assert r.json()["results"][0]["flag"] == "implausible"
    assert client.post(f"{API}/lab/orders/{o3}/release", json={}, headers=staff["lab_tech"]).status_code == 422


def test_ai_extraction_is_unverified_scrubbed_and_rule_checked(client, staff, patient, monkeypatch):
    seen = {}

    def fake_extract(text):
        seen["text"] = text
        return [{"name": "Haemoglobin", "value": 13.2, "unit": "g/dL"}, {"name": "Lipoprotein (a)", "value": 0.3, "unit": "mg/dL"},
                {"name": "S. Creatinine", "value": 1.9, "unit": "mg/dL"}]

    monkeypatch.setattr(groq_client, "extract_lab_values", fake_extract)
    oid = _order(client, staff, patient, ("CBC", "KFT"))
    pdf = make_pdf("Patient Name: Asha Verma\nPhone: 9876543210\nHaemoglobin 13.2 g/dL\nLipoprotein (a) 0.3 mg/dL\nS. Creatinine 1.9 mg/dL\n")
    r = client.post(f"{API}/lab/orders/{oid}/extract", files={"file": ("lab.pdf", pdf, "application/pdf")}, headers=staff["lab_tech"])
    assert r.status_code == 200, r.text
    assert "Asha" not in seen["text"] and "9876543210" not in seen["text"]          # PII removed before the LLM sees it
    body = r.json()
    assert [u["name"] for u in body["unmapped"]] == ["Lipoprotein (a)"]            # never silently mapped to total bilirubin
    res = {x["code"]: x for x in body["order"]["results"]}
    assert res["HGB"]["flag"] == "normal" and res["CREAT"]["flag"] == "high"       # flags come from RULES, not from the LLM
    assert all(x["verified"] is False and x["source"] == "ocr_ai" for x in res.values())
    assert client.post(f"{API}/lab/orders/{oid}/release", json={}, headers=staff["lab_tech"]).status_code == 422   # unverified
    for rid in (x["id"] for x in res.values()):
        assert client.patch(f"{API}/lab/orders/{oid}/results/{rid}", json={"verified": True}, headers=staff["lab_tech"]).status_code == 200
    assert client.post(f"{API}/lab/orders/{oid}/release", json={"summary": "Mildly raised creatinine."}, headers=staff["lab_tech"]).status_code == 200


def test_draft_explanation_needs_key_and_is_only_a_draft(client, staff, patient, monkeypatch):
    oid = _order(client, staff, patient)
    _enter(client, staff, oid, [{"code": "HGB", "value": 10.0, "unit": "g/dL"}])
    # no GROQ key configured in tests -> clear 503, not a crash
    assert client.post(f"{API}/lab/orders/{oid}/draft-explanation", json={"language": "en"}, headers=staff["lab_tech"]).status_code == 503

    monkeypatch.setattr(groq_client, "draft_lab_explanation",
                        lambda results, language="en", age=None, sex=None: {"summary": "Draft summary", "items": [{"code": "HGB", "text": "Low haemoglobin."}], "when_to_seek_care": "x"})
    r = client.post(f"{API}/lab/orders/{oid}/draft-explanation", json={"language": "hi"}, headers=staff["lab_tech"])
    assert r.status_code == 200 and r.json()["ai_draft"]["summary"] == "Draft summary"
    assert r.json()["explanation"] is None                                          # nothing reaches the patient until a human releases
    assert client.get(f"{API}/patients/{patient['id']}/lab/orders", headers=patient["h"]).json()[0]["ai_draft"] is None
    r = client.post(f"{API}/lab/orders/{oid}/release", json={"summary": "Edited by technician", "items": [{"code": "HGB", "text": "ok"}], "language": "hi"}, headers=staff["lab_tech"])
    assert r.status_code == 200 and r.json()["explanation"]["summary"] == "Edited by technician" and r.json()["explanation"]["ai_assisted"] is True


def test_ai_features_require_patient_consent(client, staff, patient, monkeypatch):
    monkeypatch.setattr(groq_client, "extract_lab_values", lambda t: [])
    oid = _order(client, staff, patient)
    assert client.patch(f"{API}/patients/{patient['id']}/consent", json={"ai_consent": False}, headers=patient["h"]).status_code == 200
    pdf = make_pdf("Haemoglobin 13.2 g/dL\n" * 3)
    assert client.post(f"{API}/lab/orders/{oid}/extract", files={"file": ("a.pdf", pdf, "application/pdf")}, headers=staff["lab_tech"]).status_code == 403
    assert client.post(f"{API}/lab/orders/{oid}/draft-explanation", json={"language": "en"}, headers=staff["lab_tech"]).status_code in (403, 422)
    assert client.post(f"{API}/patients/{patient['id']}/reports", files={"file": ("a.pdf", pdf, "application/pdf")}, headers=patient["h"]).status_code == 403
    # staff must say HOW consent was taken
    assert client.patch(f"{API}/patients/{patient['id']}/consent", json={"ai_consent": True, "consent_method": "self"}, headers=staff["reception"]).status_code == 422
    assert client.patch(f"{API}/patients/{patient['id']}/consent", json={"ai_consent": True, "consent_method": "written"}, headers=staff["reception"]).status_code == 200


def test_upload_validation_uses_real_file_content(client, staff, patient):
    oid = _order(client, staff, patient)
    fake = b"MZ\x90\x00" + b"\x00" * 200                                          # a Windows executable renamed to .pdf
    r = client.post(f"{API}/lab/orders/{oid}/extract", files={"file": ("lab.pdf", fake, "application/pdf")}, headers=staff["lab_tech"])
    assert r.status_code == 415


def test_role_boundaries_in_lab(client, staff, patient):
    oid = _order(client, staff, patient)
    assert _enter(client, staff, oid, [{"code": "HGB", "value": 12, "unit": "g/dL"}]).status_code == 200
    assert client.put(f"{API}/lab/orders/{oid}/results", json={"results": [{"code": "HGB", "value": 1, "unit": "g/dL"}]}, headers=staff["nurse"]).status_code == 403
    assert client.get(f"{API}/lab/orders/{oid}", headers=staff["reception"]).status_code == 403     # reception sees the queue, not values
    assert client.get(f"{API}/lab/orders/{oid}", headers=staff["nurse"]).status_code == 200
    assert client.get(f"{API}/lab/orders/{oid}", headers=patient["h"]).status_code == 403
    q = client.get(f"{API}/lab/orders", headers=staff["reception"]).json()
    assert q and all(o["results"] is None for o in q)


def test_unknown_panel_and_code(client, staff, patient):
    assert client.post(f"{API}/lab/orders", json={"patient_id": patient["id"], "panels": ["NOPE"]}, headers=staff["reception"]).status_code == 422
    oid = _order(client, staff, patient)
    assert _enter(client, staff, oid, [{"code": "XYZ", "value": 1}]).status_code == 422


def test_trend_for_patient(client, staff, patient):
    for v in (13.0, 12.1):
        oid = _order(client, staff, patient)
        _enter(client, staff, oid, [{"code": "HGB", "value": v, "unit": "g/dL"}])
        client.post(f"{API}/lab/orders/{oid}/release", json={}, headers=staff["lab_tech"])
    t = client.get(f"{API}/patients/{patient['id']}/lab/trends/HGB", headers=patient["h"]).json()
    assert [p["value"] for p in t["points"]] == [13.0, 12.1]
