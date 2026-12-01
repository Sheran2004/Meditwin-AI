"""Referring doctor: free text on orders, shown to staff and printed on the report."""
import fitz

API = "/api/v1"


def test_referring_doctor_is_stored_shown_and_printed(client, staff, patient):
    r = client.post(f"{API}/lab/orders", json={"patient_id": patient["id"], "panels": ["CBC"], "referring_doctor": "  Dr.   R.  Sharma, City Clinic "}, headers=staff["reception"])
    assert r.status_code == 201, r.text
    oid, acc = r.json()["id"], r.json()["accession_no"]
    assert r.json()["referring_doctor"] == "Dr. R. Sharma, City Clinic"                       # whitespace tidied
    client.post(f"{API}/lab/orders/{oid}/collect", json={"confirm_name": "Asha Verma", "confirm_dob": "1985-03-10"}, headers=staff["lab_tech"])
    client.post(f"{API}/lab/orders/{oid}/scan", json={"accession_no": acc}, headers=staff["lab_tech"])
    client.put(f"{API}/lab/orders/{oid}/results", json={"results": [{"code": "HGB", "value": 12.5, "unit": "g/dL"}]}, headers=staff["lab_tech"])
    client.post(f"{API}/lab/orders/{oid}/release", json={"summary": "ok"}, headers=staff["lab_tech"])
    assert client.get(f"{API}/lab/orders/{oid}", headers=staff["lab_tech"]).json()["referring_doctor"] == "Dr. R. Sharma, City Clinic"
    assert [o for o in client.get(f"{API}/lab/orders", headers=staff["reception"]).json() if o["id"] == oid][0]["referring_doctor"] == "Dr. R. Sharma, City Clinic"
    pdf = client.get(f"{API}/lab/orders/{oid}/report.pdf", headers=patient["h"]).content
    text = "\n".join(p.get_text() for p in fitz.open(stream=pdf, filetype="pdf"))
    assert "Referred by" in text and "Dr. R. Sharma, City Clinic" in text


def test_referring_doctor_is_optional_and_validated(client, staff, patient):
    ok = client.post(f"{API}/lab/orders", json={"patient_id": patient["id"], "panels": ["CBC"]}, headers=staff["reception"])
    assert ok.status_code == 201 and ok.json()["referring_doctor"] is None
    blank = client.post(f"{API}/lab/orders", json={"patient_id": patient["id"], "panels": ["CBC"], "referring_doctor": "   "}, headers=staff["reception"])
    assert blank.status_code == 201 and blank.json()["referring_doctor"] is None
    assert client.post(f"{API}/lab/orders", json={"patient_id": patient["id"], "panels": ["CBC"], "referring_doctor": "x" * 121}, headers=staff["reception"]).status_code == 422
    assert client.post(f"{API}/lab/orders", json={"patient_id": patient["id"], "panels": ["CBC"], "referring_doctor": "Dr A\x00B"}, headers=staff["reception"]).status_code == 422


def test_imaging_orders_carry_the_referring_doctor_too(client, staff, patient):
    r = client.post(f"{API}/imaging/studies", json={"patient_id": patient["id"], "modality": "xray", "body_part": "chest", "referring_doctor": "Dr. S. Iyer"}, headers=staff["reception"])
    assert r.status_code == 201 and r.json()["referring_doctor"] == "Dr. S. Iyer"
    assert client.get(f"{API}/imaging/studies/{r.json()['id']}", headers=staff["radiology_tech"]).json()["referring_doctor"] == "Dr. S. Iyer"
