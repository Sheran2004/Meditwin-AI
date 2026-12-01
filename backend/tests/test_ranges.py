"""Editable reference ranges, review/confirmation, change history and lab-defined extra tests."""
from app.ai import groq_client
from tests.conftest import make_pdf

API = "/api/v1"


def _ready_order(client, staff, patient, panels):
    r = client.post(f"{API}/lab/orders", json={"patient_id": patient["id"], "panels": panels}, headers=staff["reception"])
    assert r.status_code == 201, r.text
    oid, acc = r.json()["id"], r.json()["accession_no"]
    assert client.post(f"{API}/lab/orders/{oid}/collect", json={"confirm_name": "Asha Verma", "confirm_dob": "1985-03-10"}, headers=staff["lab_tech"]).status_code == 200
    assert client.post(f"{API}/lab/orders/{oid}/scan", json={"accession_no": acc}, headers=staff["lab_tech"]).status_code == 200
    return oid


def _enter(client, staff, oid, code, value, unit=None):
    r = client.put(f"{API}/lab/orders/{oid}/results", json={"results": [{"code": code, "value": value, "unit": unit}]}, headers=staff["lab_tech"])
    assert r.status_code == 200, r.text
    return next(x for x in r.json()["results"] if x["code"] == code), r.json()


def test_catalogue_is_large_and_admin_only(client, admin, staff):
    d = client.get(f"{API}/admin/ranges", headers=admin).json()
    assert d["total"] >= 80 and {"CBC", "IRON", "COAG", "CARDIAC"} <= {t["panel"] for t in d["tests"]}
    assert client.get(f"{API}/admin/ranges", headers=staff["lab_tech"]).status_code == 403
    assert client.put(f"{API}/admin/ranges/FERR", json={"ranges": {"ANY": [1, 2]}, "reason": "x" * 6}, headers=staff["lab_tech"]).status_code == 403


def test_editing_a_range_changes_new_results_only_and_is_recorded(client, admin, staff, patient):
    o1 = _ready_order(client, staff, patient, ["IRON"])
    old, _ = _enter(client, staff, o1, "FERR", 20.0, "ng/mL")
    assert old["flag"] == "normal"                                              # built-in female range 11 to 307

    body = {"ranges": {"M": [24, 336], "F": [30, 200]}, "crit_low": 5, "crit_high": None, "reason": "Our analyser's ferritin interval, per kit insert"}
    for bad in ({**body, "ranges": {"F": [200, 30]}}, {**body, "reason": "no"}, {**body, "ranges": {"X": [1, 2]}}, {**body, "ranges": {"ANY": [1, 5], "M": [1, 5]}},
                {**body, "crit_low": 40}, {**body, "ranges": {"F": [None, None]}}):
        assert client.put(f"{API}/admin/ranges/FERR", json=bad, headers=admin).status_code == 422, bad
    assert client.put(f"{API}/admin/ranges/NOPE", json=body, headers=admin).status_code == 404
    r = client.put(f"{API}/admin/ranges/FERR", json=body, headers=admin)
    assert r.status_code == 200 and r.json()["source"] == "edited" and r.json()["ranges"]["F"] == [30, 200] and r.json()["confirmed"] is True

    o2 = _ready_order(client, staff, patient, ["IRON"])
    new, detail = _enter(client, staff, o2, "FERR", 20.0, "ng/mL")
    assert new["flag"] == "low" and new["ref_text"].startswith("30")            # same value, now judged against the lab's own range
    again = client.get(f"{API}/lab/orders/{o1}", headers=staff["lab_tech"]).json()["results"][0]
    assert again["flag"] == "normal" and again["ref_text"] != new["ref_text"]    # the earlier result is not rewritten

    h = client.get(f"{API}/admin/ranges/FERR/history", headers=admin).json()
    assert len(h) == 1 and h[0]["reason"].startswith("Our analyser") and h[0]["old"]["ranges"]["F"] == [11.0, 307.0] and h[0]["new"]["ranges"]["F"] == [30.0, 200.0]
    assert "FERR" not in detail["unconfirmed_ranges"]                            # editing it yourself counts as reviewing it

    # reset to the built-in default
    assert client.post(f"{API}/admin/ranges/FERR/reset", json={"reason": "Back to defaults"}, headers=admin).status_code == 200
    assert client.post(f"{API}/admin/ranges/FERR/reset", json={"reason": "Back to defaults"}, headers=admin).status_code == 409
    o3 = _ready_order(client, staff, patient, ["IRON"])
    assert _enter(client, staff, o3, "FERR", 20.0, "ng/mL")[0]["flag"] == "normal"
    assert len(client.get(f"{API}/admin/ranges/FERR/history", headers=admin).json()) == 2


def test_unconfirmed_defaults_are_flagged_until_the_lab_confirms_them(client, admin, staff, patient):
    oid = _ready_order(client, staff, patient, ["CBC"])
    _, detail = _enter(client, staff, oid, "MCHC", 33.0, "g/dL")
    assert "MCHC" in detail["unconfirmed_ranges"]
    assert client.post(f"{API}/admin/ranges/MCHC/confirm", headers=admin).json()["confirmed"] is True
    assert "MCHC" not in client.get(f"{API}/lab/orders/{oid}", headers=staff["lab_tech"]).json()["unconfirmed_ranges"]
    n = client.post(f"{API}/admin/ranges/confirm-all", json={"reason": "Reviewed with pathologist, 29 Oct"}, headers=admin).json()["confirmed"]
    assert n > 0
    assert client.get(f"{API}/admin/ranges", headers=admin).json()["unconfirmed"] == 0


def test_lab_can_add_its_own_test(client, admin, staff, patient, monkeypatch):
    body = {"code": "ZZTEST", "name": "Test Marker Z", "unit": "U/L", "panel": "ZPANEL", "panel_name": "Special markers", "aliases": ["TMZ"],
            "ranges": {"ANY": [10, 50]}, "crit_high": 500, "plaus_max": 5000, "reason": "Send-out marker we run in house"}
    assert client.post(f"{API}/admin/tests", json={**body, "code": "hgb"}, headers=admin).status_code == 422
    assert client.post(f"{API}/admin/tests", json={**body, "code": "HGB"}, headers=admin).status_code == 409
    assert client.post(f"{API}/admin/tests", json={**body, "code": "ZZOTHER", "name": "Haemoglobin"}, headers=admin).status_code == 409   # name already used
    assert client.post(f"{API}/admin/tests", json=body, headers=staff["lab_tech"]).status_code == 403
    r = client.post(f"{API}/admin/tests", json=body, headers=admin)
    assert r.status_code == 201 and r.json()["source"] == "custom"

    panels = client.get(f"{API}/lab/panels", headers=staff["reception"]).json()["panels"]
    assert any(p["code"] == "ZPANEL" and p["tests"][0]["code"] == "ZZTEST" for p in panels)
    oid = _ready_order(client, staff, patient, ["ZPANEL"])
    res, _ = _enter(client, staff, oid, "ZZTEST", 60.0, "U/L")
    assert res["flag"] == "high" and res["name"] == "Test Marker Z"

    # the AI reader maps the lab's own test by name
    monkeypatch.setattr(groq_client, "extract_lab_values", lambda t: [{"name": "TMZ", "value": 20.0, "unit": "U/L"}])
    o2 = _ready_order(client, staff, patient, ["ZPANEL"])
    x = client.post(f"{API}/lab/orders/{o2}/extract", files={"file": ("a.pdf", make_pdf("TMZ 20 U/L\n" * 3), "application/pdf")}, headers=staff["lab_tech"])
    assert x.status_code == 200 and x.json()["unmapped"] == [] and x.json()["order"]["results"][0]["code"] == "ZZTEST"

    # used tests are retired (kept for old results), not deleted
    assert client.delete(f"{API}/admin/tests/HGB", headers=admin).status_code == 404
    assert client.delete(f"{API}/admin/tests/ZZTEST", headers=admin).status_code == 204
    assert all(p["code"] != "ZPANEL" for p in client.get(f"{API}/lab/panels", headers=staff["reception"]).json()["panels"])
    assert client.get(f"{API}/lab/orders/{oid}", headers=staff["lab_tech"]).json()["results"][0]["name"] == "Test Marker Z"
