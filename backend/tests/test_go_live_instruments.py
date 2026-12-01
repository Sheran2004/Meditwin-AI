"""Analyser interface: HL7 and ASTM parsing, instrument keys, ingest rules, code maps, inbox and safety rules."""
from app.instruments import parsers
from tests.conftest import PW, _email, hdr, login

API = "/api/v1"


def hl7(acc, obx=None, pid=True, mtype="ORU^R01"):
    obx = obx if obx is not None else ["OBX|1|NM|WBC^White Blood Cells||7.5|10*3/uL|4.0-11.0|N|||F", "OBX|2|NM|HGB^Haemoglobin||6.5|g/dL|12-15|LL|||F"]
    segs = [f"MSH|^~\\&|HEMA|LAB|MT|MT|20261110101500||{mtype}|MSG{abs(hash((acc, tuple(obx)))) % 10**8}|P|2.3"]
    if pid:
        segs.append("PID|1||MRN123||SECRET^PATIENT||19850310|F")
    segs.append(f"OBR|1||{acc}|CBC^Complete Blood Count")
    return "\x0b" + "\r".join(segs + obx) + "\r\x1c\r"


def astm(acc, rs=None):
    rs = rs if rs is not None else ["R|1|^^^CREAT|1.9|mg/dL|0.6-1.1|H||F", "R|2|^^^UREA|55|mg/dL|15-40|H||F"]
    return "\r".join(["H|\\^&|||Chem|||||||P|1", "P|1||PAT1||DOE^JOHN", f"O|1|{acc}||^^^KFT|R", *rs, "L|1|N"]) + "\r"


# ---------------- parsers ----------------

def test_hl7_parser_takes_numbers_only_and_ignores_patient_identity_and_flags():
    r = parsers.parse_hl7(hl7("LAB-1-0001", ["OBX|1|NM|WBC^WBC||7.5|10*3/uL|||||F", "OBX|2|ST|NOTE^Comment||clumps|||||F", "OBX|3|NM|PLT^Platelets||245|10*3/uL|||||P",
                                              "OBX|4|SN|HGB^Hb||^6.5|g/dL|||||F", "OBX|5|NM|RBC^RBC||<0.5||||||F", "OBX|6|NM|X^X||9||||||X", "OBX|7|NM|MCV^MCV||88,5|fL|||||C"]))
    assert r.accession_no == "LAB-1-0001" and not r.errors
    assert [(x.code, x.value, x.unit) for x in r.results] == [("WBC", 7.5, "10*3/uL"), ("HGB", 6.5, "g/dL"), ("MCV", 88.5, "fL")]
    reasons = {s["code"]: s["reason"] for s in r.skipped}
    assert "not a plain number" in reasons["NOTE"] and "not a plain number" in reasons["RBC"] and "'P'" in reasons["PLT"] and "'X'" in reasons["X"]


def test_hl7_parser_rejects_the_wrong_things():
    assert "MSH" in parsers.parse_hl7("garbage").errors[0]
    assert "ORU" in parsers.parse_hl7(hl7("A-1", mtype="ADT^A01")).errors[0]
    two = hl7("A-1").replace("OBX|1", "OBR|2||B-2|X\rOBX|1", 1)
    assert "more than one sample" in parsers.parse_hl7(two).errors[0]
    assert parsers.parse_hl7(hl7("A-1", obx=["OBX|%d|NM|C%d^C||1|u|||||F" % (i, i) for i in range(400)])).errors             # too many results


def test_astm_parser_and_framing_leftovers():
    r = parsers.parse_astm(astm("LAB-1-0002", ["R|1|^^^CREAT|1.9|mg/dL|0.6-1.1|H||F", "R|2|^^^UREA|Positive|||||F", "R|3|BUN|20|mg/dL||||P", "R|4|^^^UA|5.2|mg/dL||||C"]))
    assert r.accession_no == "LAB-1-0002" and [(x.code, x.value) for x in r.results] == [("CREAT", 1.9), ("UA", 5.2)] and len(r.skipped) == 2 and not r.errors
    framed = "\x021" + astm("LAB-1-0003").replace("\r", "\r\x03AB\r\n\x022", 1)                                       # STX, frame number, ETX and checksum left in
    assert parsers.parse_astm(framed).accession_no == "LAB-1-0003" and len(parsers.parse_astm(framed).results) == 2
    assert parsers.parse_astm("x").errors and "more than one" in parsers.parse_astm(astm("A-1") + "O|2|B-2||^^^X|R\r").errors[0]


def test_stored_text_never_contains_patient_segments():
    assert "SECRET" not in parsers.redact("hl7", hl7("A-1")) and "OBX" in parsers.redact("hl7", hl7("A-1"))
    assert "DOE" not in parsers.redact("astm", astm("A-1")) and "R|1" in parsers.redact("astm", astm("A-1"))


# ---------------- API ----------------

def _instrument(client, admin, protocol="hl7", name=None):
    r = client.post(f"{API}/admin/instruments", json={"name": name or f"Analyser {_email('i')[:12]}", "vendor_model": "Test 3-part", "protocol": protocol}, headers=admin)
    assert r.status_code == 201, r.text
    return r.json()["instrument"], r.json()["api_key"]


def _ingest(client, key, message):
    return client.post(f"{API}/instruments/ingest", json={"message": message}, headers={"X-Instrument-Key": key})


def _order(client, staff, patient, panels=("CBC",), scan=True):
    r = client.post(f"{API}/lab/orders", json={"patient_id": patient["id"], "panels": list(panels)}, headers=staff["reception"]).json()
    if scan:
        client.post(f"{API}/lab/orders/{r['id']}/collect", json={"confirm_name": "Asha Verma", "confirm_dob": "1985-03-10"}, headers=staff["lab_tech"])
        assert client.post(f"{API}/lab/orders/{r['id']}/scan", json={"accession_no": r["accession_no"]}, headers=staff["lab_tech"]).status_code == 200
    return r["id"], r["accession_no"]


def test_instrument_keys_are_secret_and_revocable(client, admin, staff):
    inst, key = _instrument(client, admin)
    assert key.startswith("mti_") and inst["key_prefix"] == key[:10] and "api_key" not in str(client.get(f"{API}/admin/instruments", headers=admin).json())
    assert client.post(f"{API}/admin/instruments", json={"name": "X Y", "protocol": "hl7"}, headers=staff["lab_tech"]).status_code == 403
    assert client.post(f"{API}/admin/instruments", json={"name": "Bad", "protocol": "serial"}, headers=admin).status_code == 422
    for bad in ("", "nope", "mti_" + "x" * 43, key[:-1]):
        assert client.get(f"{API}/instruments/ping", headers={"X-Instrument-Key": bad}).status_code == 401
    assert client.get(f"{API}/instruments/ping", headers={"X-Instrument-Key": key}).json()["ok"] is True
    assert client.get(f"{API}/instruments/ping", headers=staff["lab_tech"]).status_code == 401                    # a person's login is not an instrument key
    assert client.post(f"{API}/admin/instruments/{inst['id']}/rotate-key", headers=staff["lab_tech"]).status_code == 403
    new = client.post(f"{API}/admin/instruments/{inst['id']}/rotate-key", headers=admin).json()["api_key"]
    assert client.get(f"{API}/instruments/ping", headers={"X-Instrument-Key": key}).status_code == 401 and client.get(f"{API}/instruments/ping", headers={"X-Instrument-Key": new}).status_code == 200
    client.patch(f"{API}/admin/instruments/{inst['id']}", json={"active": False}, headers=admin)
    assert client.get(f"{API}/instruments/ping", headers={"X-Instrument-Key": new}).status_code == 401
    assert client.get(f"{API}/instruments/ping").status_code in (401, 422)


def test_results_arrive_unverified_and_are_judged_by_our_rules(client, admin, staff, patient):
    _, key = _instrument(client, admin)
    oid, acc = _order(client, staff, patient)
    r = _ingest(client, key, hl7(acc, ["OBX|1|NM|HGB^Haemoglobin||65|g/L|12-15|N|||F", "OBX|2|NM|WBC^WBC||7.5|10*3/uL|4-11|H|||F", "OBX|3|NM|ZZZ^Unknown||1|u|||||F"]))
    assert r.status_code == 200 and r.json()["status"] == "applied" and sorted(r.json()["applied"]) == ["HGB", "WBC"] and r.json()["unmapped"] == 1
    o = client.get(f"{API}/lab/orders/{oid}", headers=staff["lab_tech"]).json()
    by = {x["code"]: x for x in o["results"]}
    assert by["HGB"]["value"] == 6.5 and by["HGB"]["flag"] == "critical_low" and by["HGB"]["source"] == "analyser"      # g/L converted; the analyser's own 'N' flag is ignored
    assert by["WBC"]["flag"] == "normal"                                                                                # the analyser said 'H': ignored
    assert not by["HGB"]["verified"] and o["n_unverified"] == 2 and o["status"] == "in_review"
    rel = client.post(f"{API}/lab/orders/{oid}/release", json={"summary": "x", "acknowledge_critical": True}, headers=staff["lab_tech"])
    assert rel.status_code in (409, 422) or rel.json().get("status") != "released"                                      # a person must verify first
    for x in o["results"]:
        client.patch(f"{API}/lab/orders/{oid}/results/{x['id']}", json={"verified": True}, headers=staff["lab_tech"])
    assert client.post(f"{API}/lab/orders/{oid}/release", json={"summary": "ok", "acknowledge_critical": True}, headers=staff["lab_tech"]).status_code == 200


def test_duplicates_corrections_and_stored_text(client, admin, staff, patient):
    inst, key = _instrument(client, admin)
    oid, acc = _order(client, staff, patient)
    msg = hl7(acc)
    a, b = _ingest(client, key, msg).json(), _ingest(client, key, msg).json()
    assert a["message_id"] == b["message_id"] and b["duplicate"] is True and len(client.get(f"{API}/lab/orders/{oid}", headers=staff["lab_tech"]).json()["results"]) == 2
    fix = _ingest(client, key, hl7(acc, ["OBX|1|NM|HGB^Haemoglobin||11.2|g/dL|||||C"])).json()                         # a corrected value is a different message
    assert fix["status"] == "applied"
    assert next(x for x in client.get(f"{API}/lab/orders/{oid}", headers=staff["lab_tech"]).json()["results"] if x["code"] == "HGB")["value"] == 11.2
    stored = client.get(f"{API}/lab/analyser-inbox/{a['message_id']}", headers=staff["lab_tech"]).json()
    assert "SECRET" not in stored["raw"] and "PID" not in stored["raw"] and "OBX" in stored["raw"]


def test_nothing_is_filed_until_the_sample_is_confirmed_or_a_person_decides(client, admin, staff, patient):
    inst, key = _instrument(client, admin)
    oid, acc = _order(client, staff, patient, scan=False)
    held = _ingest(client, key, hl7(acc)).json()
    assert held["status"] == "held" and "barcode" in held["error"]
    assert client.get(f"{API}/lab/orders/{oid}", headers=staff["lab_tech"]).json()["results"] == []                     # nothing was filed
    box = client.get(f"{API}/lab/analyser-inbox?state=held", headers=staff["lab_tech"]).json()
    assert held["message_id"] in [m["id"] for m in box]
    assert client.post(f"{API}/lab/analyser-inbox/{held['message_id']}/attach", json={"order_id": oid}, headers=staff["lab_tech"]).status_code == 409    # still not scanned
    client.post(f"{API}/lab/orders/{oid}/collect", json={"confirm_name": "Asha Verma", "confirm_dob": "1985-03-10"}, headers=staff["lab_tech"])
    client.post(f"{API}/lab/orders/{oid}/scan", json={"accession_no": acc}, headers=staff["lab_tech"])
    ok = client.post(f"{API}/lab/analyser-inbox/{held['message_id']}/attach", json={"order_id": oid}, headers=staff["lab_tech"])
    assert ok.status_code == 200 and ok.json()["status"] == "applied" and len(client.get(f"{API}/lab/orders/{oid}", headers=staff["lab_tech"]).json()["results"]) == 2
    assert client.post(f"{API}/lab/analyser-inbox/{held['message_id']}/attach", json={"order_id": oid}, headers=staff["lab_tech"]).status_code == 409   # only once

    # a message for another sample number can be attached only by explicit confirmation, and that is audited
    other, acc2 = _order(client, staff, patient)
    wrong = _ingest(client, key, hl7("LAB-999999-9999")).json()
    assert wrong["status"] == "unmatched"
    url = f"{API}/lab/analyser-inbox/{wrong['message_id']}/attach"
    assert client.post(url, json={"order_id": other}, headers=staff["lab_tech"]).status_code == 409
    assert client.post(url, json={"order_id": other, "confirm_mismatch": True}, headers=staff["lab_tech"]).status_code == 200
    assert any("MISMATCH CONFIRMED" in str(r) for r in client.get(f"{API}/admin/audit?action=lab.analyser&limit=50", headers=admin).json())
    d = _ingest(client, key, hl7("LAB-999999-9998")).json()
    assert client.post(f"{API}/lab/analyser-inbox/{d['message_id']}/dismiss", json={"reason": "wrong lab"}, headers=staff["lab_tech"]).json()["status"] == "dismissed"


def test_released_reports_are_never_overwritten_by_a_machine(client, admin, staff, patient):
    _, key = _instrument(client, admin)
    oid, acc = _order(client, staff, patient)
    client.put(f"{API}/lab/orders/{oid}/results", json={"results": [{"code": "HGB", "value": 13.0, "unit": "g/dL"}]}, headers=staff["lab_tech"])
    client.post(f"{API}/lab/orders/{oid}/release", json={"summary": "ok"}, headers=staff["lab_tech"])
    r = _ingest(client, key, hl7(acc)).json()
    assert r["status"] == "held" and "already released" in r["error"]
    assert client.get(f"{API}/lab/orders/{oid}", headers=staff["lab_tech"]).json()["results"][0]["value"] == 13.0


def test_code_map_translates_the_machines_own_codes(client, admin, staff, patient):
    inst, key = _instrument(client, admin, "astm")
    oid, acc = _order(client, staff, patient, ("KFT",))
    msg = astm(acc, ["R|1|^^^C-X|1.9||||F", "R|2|^^^UREA|55|mg/dL||||F"])
    none = _ingest(client, key, msg).json()
    assert sorted(none["applied"]) == ["UREA"] and none["unmapped"] == 1                                                # UREA is a known name; C-X is not
    put = f"{API}/admin/instruments/{inst['id']}/codes"
    assert client.put(put, json=[{"instrument_code": "C-X", "analyte_code": "NOPE"}], headers=admin).status_code == 422
    assert client.put(put, json=[{"instrument_code": "C-X", "analyte_code": "CREAT"}, {"instrument_code": "c-x", "analyte_code": "UA"}], headers=admin).status_code == 422      # duplicate
    assert client.put(put, json=[{"instrument_code": "C-X", "analyte_code": "CREAT", "unit": "mg/dL"}], headers=staff["lab_tech"]).status_code == 403
    assert client.put(put, json=[{"instrument_code": "C-X", "analyte_code": "CREAT", "unit": "mg/dL"}], headers=admin).json()["saved"] == 1
    again = _ingest(client, key, msg.replace("55", "56")).json()
    assert sorted(again["applied"]) == ["CREAT", "UREA"] and again["unmapped"] == 0                                    # the missing unit came from the map
    assert {x["code"] for x in client.get(f"{API}/lab/orders/{oid}", headers=staff["lab_tech"]).json()["results"]} == {"CREAT", "UREA"}


def test_bad_messages_and_boundaries(client, admin, staff, patient):
    inst, key = _instrument(client, admin)
    assert _ingest(client, key, "this is not hl7 at all").json()["status"] == "error"
    assert _ingest(client, key, "x" * 200_001).status_code == 422
    assert client.post(f"{API}/instruments/ingest", json={}, headers={"X-Instrument-Key": key}).status_code == 422
    two = hl7("LAB-1-1111").replace("OBX|1", "OBR|2||LAB-1-2222|X\rOBX|1", 1)
    assert _ingest(client, key, two).json()["status"] == "error"
    assert _ingest(client, key, hl7("LAB-1-3333", obx=["OBX|1|ST|N^N||text|||||F"])).json()["status"] == "held"
    for who in ("nurse", "reception", "radiology_tech"):
        assert client.get(f"{API}/lab/analyser-inbox", headers=staff[who]).status_code == 403
    assert client.get(f"{API}/lab/analyser-inbox", headers=patient["h"]).status_code == 403


def test_another_labs_machine_cannot_touch_this_labs_orders(client, admin, staff, patient):
    oid, acc = _order(client, staff, patient)
    slug = "inst-" + _email("x").split("-")[1][:6]
    adm = _email("instb")
    made = client.post(f"{API}/platform/orgs", json={"name": "Instrument Lab B", "slug": slug, "admin_email": adm, "admin_name": "B Admin"}, headers=admin).json()
    t = login(client, adm, made["temporary_password"])
    client.post(f"{API}/auth/change-password", json={"current_password": made["temporary_password"], "new_password": PW}, headers=hdr(t))
    b_admin = hdr(login(client, adm))
    _, b_key = _instrument(client, b_admin)
    assert _ingest(client, b_key, hl7(acc)).json()["status"] == "unmatched"                                              # lab A's sample number means nothing in lab B
    assert client.get(f"{API}/lab/orders/{oid}", headers=staff["lab_tech"]).json()["results"] == []
    assert client.get(f"{API}/admin/instruments", headers=b_admin).json() != client.get(f"{API}/admin/instruments", headers=admin).json()
