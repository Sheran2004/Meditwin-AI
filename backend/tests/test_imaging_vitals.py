"""Imaging workflow, DICOM privacy, NEWS2 monitoring and admin analytics."""
import io
import json

import numpy as np
import pydicom
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, generate_uid

from app.imaging import triage
from tests.conftest import synthetic_xray

API = "/api/v1"


def _study(client, staff, patient, modality="xray", body_part="chest"):
    r = client.post(f"{API}/imaging/studies", json={"patient_id": patient["id"], "modality": modality, "body_part": body_part}, headers=staff["reception"])
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _upload(client, staff, sid, data, name="scan.png"):
    return client.post(f"{API}/imaging/studies/{sid}/image", files={"file": (name, data, "application/octet-stream")}, headers=staff["radiology_tech"])


def _screen(client, staff, sid, answers):
    return client.post(f"{API}/imaging/studies/{sid}/screening", json={"answers": answers}, headers=staff["radiology_tech"])


def make_dicom() -> bytes:
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID, meta.MediaStorageSOPInstanceUID, meta.TransferSyntaxUID = "1.2.840.10008.5.1.4.1.1.1", generate_uid(), ExplicitVRLittleEndian
    ds = FileDataset(None, {}, file_meta=meta, preamble=b"\0" * 128)
    ds.PatientName, ds.PatientID, ds.InstitutionName = "SECRET^NAME", "MRN-998877", "Private Hospital"
    ds.Modality, ds.BodyPartExamined, ds.Rows, ds.Columns = "CR", "CHEST", 64, 64
    ds.SamplesPerPixel, ds.PhotometricInterpretation, ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 1, "MONOCHROME2", 16, 12, 11, 0
    ds.PixelData = (np.random.default_rng(1).integers(0, 4000, (64, 64))).astype("uint16").tobytes()
    buf = io.BytesIO()
    pydicom.dcmwrite(buf, ds, enforce_file_format=True)
    return buf.getvalue()


def test_mri_safety_screening_blocks_until_documented_override(client, staff, patient):
    sid = _study(client, staff, patient, "mri", "head")
    r = _screen(client, staff, sid, {"pacemaker_icd": True})
    assert r.json()["screening_status"] == "blocked"
    assert _upload(client, staff, sid, synthetic_xray()).status_code == 409                       # cannot scan while blocked
    assert client.post(f"{API}/imaging/studies/{sid}/override", json={"reason": "short"}, headers=staff["radiology_tech"]).status_code == 422
    r = client.post(f"{API}/imaging/studies/{sid}/override", json={"reason": "Device card shows MR-conditional model, checked by MR physicist"}, headers=staff["radiology_tech"])
    assert r.status_code == 200
    assert _upload(client, staff, sid, synthetic_xray()).status_code == 200


def test_xray_quality_check_retake_and_release(client, staff, patient):
    sid = _study(client, staff, patient)
    assert _screen(client, staff, sid, {"pregnant": False, "metal_on_body": True}).json()["screening_status"] == "clear"
    r = _upload(client, staff, sid, synthetic_xray(blur=6))
    assert r.json()["qc"]["verdict"] == "consider_retake" and r.json()["est_dose_msv"] == 0.1
    assert client.post(f"{API}/imaging/studies/{sid}/release", json={}, headers=staff["radiology_tech"]).status_code == 422
    assert client.post(f"{API}/imaging/studies/{sid}/release", json={"acknowledge_retake": True}, headers=staff["radiology_tech"]).status_code == 200


def test_patient_sees_prep_and_summary_but_never_ai_or_qc(client, staff, patient):
    sid = _study(client, staff, patient, "ct", "abdomen")
    mine = client.get(f"{API}/patients/{patient['id']}/imaging", headers=patient["h"]).json()[0]
    assert mine["prep_instructions"]["en"] and mine["prep_instructions"]["hi"] and mine["patient_summary"] is None
    assert "qc" not in mine and "ai" not in mine and "screening" not in mine
    _screen(client, staff, sid, {"contrast_planned": False})
    _upload(client, staff, sid, synthetic_xray())
    assert client.get(f"{API}/imaging/studies/{sid}/image", headers=patient["h"]).status_code == 403     # not released yet
    client.post(f"{API}/imaging/studies/{sid}/release", json={"tech_notes": "internal note"}, headers=staff["radiology_tech"])
    mine = client.get(f"{API}/patients/{patient['id']}/imaging", headers=patient["h"]).json()[0]
    assert "not a medical report" in mine["patient_summary"] and mine["has_image"] is True
    assert "internal note" not in json.dumps(mine)
    r = client.get(f"{API}/imaging/studies/{sid}/image", headers=patient["h"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.headers["cache-control"] == "no-store"
    assert client.get(f"{API}/imaging/studies/{sid}/image", headers=staff["reception"]).status_code == 403


def test_non_image_upload_rejected_by_content(client, staff, patient):
    sid = _study(client, staff, patient)
    _screen(client, staff, sid, {"pregnant": False})
    assert _upload(client, staff, sid, b"MZ\x90\x00" + b"\0" * 300, "scan.png").status_code == 415


def test_dicom_is_converted_and_phi_is_dropped(client, staff, patient):
    sid = _study(client, staff, patient)
    _screen(client, staff, sid, {"pregnant": False})
    r = _upload(client, staff, sid, make_dicom(), "scan.dcm")
    assert r.status_code == 200, r.text
    assert r.json()["image_kind"] == "dicom"
    assert "SECRET" not in json.dumps(r.json()) and "MRN-998877" not in json.dumps(r.json()) and "Private Hospital" not in json.dumps(r.json())
    assert client.get(f"{API}/imaging/studies/{sid}/image", headers=staff["radiology_tech"]).headers["content-type"] == "image/png"


def test_ai_second_look_guards(client, staff, patient):
    mri = _study(client, staff, patient, "mri", "head")
    _screen(client, staff, mri, {})
    _upload(client, staff, mri, synthetic_xray())
    assert client.post(f"{API}/imaging/studies/{mri}/ai-second-look", headers=staff["radiology_tech"]).status_code == 422   # no model for MRI: we don't pretend
    cx = _study(client, staff, patient)
    _screen(client, staff, cx, {"pregnant": False})
    assert client.post(f"{API}/imaging/studies/{cx}/ai-second-look", headers=staff["radiology_tech"]).status_code == 409    # needs an image first
    _upload(client, staff, cx, synthetic_xray())
    r = client.post(f"{API}/imaging/studies/{cx}/ai-second-look", headers=staff["radiology_tech"])
    assert r.status_code == (200 if triage.available() else 503)


def test_dose_passport(client, staff, patient):
    for modality, part in (("xray", "chest"), ("ct", "chest"), ("mri", "head")):
        sid = _study(client, staff, patient, modality, part)
        _screen(client, staff, sid, {"pregnant": False} if modality != "mri" else {})
        _upload(client, staff, sid, synthetic_xray())
        client.post(f"{API}/imaging/studies/{sid}/release", json={"acknowledge_retake": True}, headers=staff["radiology_tech"])
    p = client.get(f"{API}/patients/{patient['id']}/dose-passport", headers=patient["h"]).json()
    assert p["total_msv"] == 7.1 and len(p["exams"]) == 3 and p["equivalent_days_of_natural_background"] > 1000


def test_worklist_hides_clinical_details_from_reception(client, staff, patient):
    sid = _study(client, staff, patient)
    _screen(client, staff, sid, {"pregnant": True})
    rows = {r["id"]: r for r in client.get(f"{API}/imaging/studies", headers=staff["reception"]).json()}
    assert rows[sid]["screening"] is None and rows[sid]["qc"] is None
    assert client.get(f"{API}/imaging/studies/{sid}", headers=staff["reception"]).status_code == 403


def test_news2_alert_ward_board_and_privacy_of_sms(client, staff, patient):
    bad = {"respiration": 26, "spo2": 90, "on_oxygen": True, "bp_systolic": 88, "heart_rate": 135, "consciousness": "confusion", "temperature": 39.5}
    r = client.post(f"{API}/patients/{patient['id']}/vitals", json=bad, headers=staff["nurse"])
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["news2"]["score"] == 19 and b["news2"]["band"] == "high" and b["alert_raised"] is True
    alerts = client.get(f"{API}/patients/{patient['id']}/vitals/alerts", headers=staff["nurse"]).json()
    assert any(a["trigger_vital"] == "news2" for a in alerts) and all(a["sent_via"] == "log_only" for a in alerts)   # no Twilio in tests
    board = client.get(f"{API}/vitals/board", headers=staff["nurse"]).json()
    assert board[0]["patient_id"] == patient["id"] and board[0]["news2_band"] == "high"
    ok = client.post(f"{API}/patients/{patient['id']}/vitals", json={"respiration": 16, "spo2": 98, "bp_systolic": 120, "heart_rate": 70, "temperature": 37.0}, headers=patient["h"])
    assert ok.json()["news2"]["band"] == "low" and ok.json()["alert_raised"] is False
    assert client.post(f"{API}/patients/{patient['id']}/vitals", json={"spo2": 20}, headers=patient["h"]).status_code == 422   # impossible value rejected


def test_admin_analytics_and_privacy_defaults(client, admin, staff, patient):
    r = client.get(f"{API}/analytics/overview", headers=admin)
    assert r.status_code == 200
    d = r.json()
    assert {"people", "monitoring", "lab", "imaging"} <= set(d) and d["people"]["patients"] >= 1
    # emergency-contact SMS text never carries readings
    from app.services.alert_service import SMS_TEXT
    assert not any(ch.isdigit() for ch in SMS_TEXT)
