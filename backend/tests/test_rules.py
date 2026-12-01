"""Pure-logic tests for the clinical rules (no database)."""
import io
from datetime import datetime

import pytest
from PIL import Image

from app.imaging import qc
from app.privacy import scrub_text
from app.rules import dose, imaging_rules, lab_engine, news2, screening
from app.rules.reference_ranges import resolve_code
from tests.conftest import synthetic_xray


def test_flags_and_sex_specific_ranges():
    assert lab_engine.evaluate("HGB", 12.5, "g/dL", "F")["flag"] == "normal"
    assert lab_engine.evaluate("HGB", 12.5, "g/dL", "M")["flag"] == "low"
    assert lab_engine.evaluate("HGB", 6.5, "g/dL", "F")["flag"] == "critical_low"
    assert lab_engine.evaluate("K", 6.8, "mmol/L")["flag"] == "critical_high"
    assert lab_engine.evaluate("HDL", 35, "mg/dL", "M")["flag"] == "low"


def test_unit_conversion_and_plausibility():
    r = lab_engine.evaluate("HGB", 130, "g/L", "M")
    assert r["value"] == 13.0 and r["flag"] == "normal"
    assert lab_engine.evaluate("WBC", 7500, "/cumm")["value"] == 7.5
    assert lab_engine.evaluate("PLT", 2.5, "lakh/cumm")["value"] == 250
    r = lab_engine.evaluate("HGB", 95, "g/dL")          # someone typed 9.5 as 95
    assert r["flag"] == "implausible" and r["severity"] == lab_engine.SEV_IMPLAUSIBLE


def test_delta_check():
    r = lab_engine.evaluate("HGB", 8.0, "g/dL", "F", prev={"value": 12.5, "at": datetime(2026, 1, 1)})
    assert r["delta"]["flagged"] is True
    r = lab_engine.evaluate("HGB", 12.0, "g/dL", "F", prev={"value": 12.5, "at": datetime(2026, 1, 1)})
    assert r["delta"]["flagged"] is False


def test_egfr_ckd_epi_2021_known_values():
    assert lab_engine.egfr_ckd_epi_2021(1.0, 60, "M") == pytest.approx(86.2, abs=0.5)
    assert lab_engine.egfr_ckd_epi_2021(0.8, 50, "F") == pytest.approx(89.7, abs=0.5)
    assert lab_engine.ckd_stage(28) == "G4"


def test_calculated_values():
    c = {x["code"]: x for x in lab_engine.calculated_values({"HGB": 9.0, "MCV": 72, "TC": 220, "HDL": 45, "TG": 150, "CREAT": 1.4}, 55, "M")}
    assert "microcytic" in c["ANAEMIA_PATTERN"]["value"]
    assert c["NONHDL"]["value"] == 175 and c["LDL_CALC"]["value"] == pytest.approx(145, abs=0.1) and "EGFR" in c


def test_name_resolution_is_exact():
    assert resolve_code("Hb") == "HGB" and resolve_code("S. Creatinine") == "CREAT" and resolve_code("Haemoglobin (Hb)") == "HGB"
    assert resolve_code("Direct bilirubin") == "DBIL" != resolve_code("Total bilirubin")   # never mixed up with total bilirubin
    assert resolve_code("Lipoprotein (a)") is None and resolve_code("Some new marker") is None


def test_news2_reference_cases():
    assert news2.compute_news2(16, 97, False, 120, 70, "alert", 37.0)["score"] == 0
    r = news2.compute_news2(26, 90, True, 88, 135, "confusion", 39.5)
    assert r["score"] == 19 and r["band"] == "high"
    r = news2.compute_news2(14, 96, False, 120, 75, "confusion", 37.0)   # single parameter = 3
    assert r["score"] == 3 and r["band"] == "low_medium" and r["needs_alert"]
    r = news2.compute_news2(22, 94, False, 105, 95, "alert", 38.5)
    assert r["score"] == 6 and r["band"] == "medium"


def test_screening_tools():
    assert screening.idrs(52, 95, "M", "sedentary", "one_parent")["score"] == 80
    assert screening.idrs(30, 70, "F", "vigorous", "none")["category"] == "Low risk"
    assert screening.bmi_category_asia(screening.bmi(170, 75)) == "Obese class I"
    assert screening.bp_category(135, 85).startswith("Stage 1")


def test_mri_pacemaker_is_blocked_and_contrast_needs_egfr():
    assert imaging_rules.evaluate_screening("mri", {"pacemaker_icd": True})["status"] == "blocked"
    r = imaging_rules.evaluate_screening("ct", {"contrast_planned": True}, egfr=None)
    assert r["status"] == "needs_review"
    r = imaging_rules.evaluate_screening("ct", {"contrast_planned": True}, egfr=25)
    assert any("eGFR" in f["message"] for f in r["findings"])
    assert imaging_rules.evaluate_screening("xray", {"pregnant": False, "metal_on_body": True})["status"] == "clear"


def test_dose_table():
    assert dose.estimate_dose_msv("ct", "chest") == 7.0 and dose.estimate_dose_msv("mri", "head") == 0.0


def test_qc_detects_bad_images():
    def verdict(b): return qc.analyze_image(Image.open(io.BytesIO(b)))
    assert verdict(synthetic_xray())["verdict"] == "acceptable"
    assert verdict(synthetic_xray(brightness=0.3))["verdict"] == "consider_retake"      # underexposed
    assert verdict(synthetic_xray(blur=6))["verdict"] == "consider_retake"              # blurred
    assert any(i["code"] == "low_resolution" for i in verdict(synthetic_xray(size=300))["issues"])


def test_pii_scrubbing_keeps_lab_values():
    t = scrub_text("Patient Name: Asha Verma\nMobile 98765 43210\nHb 13.5 g/dL\nAsha's sample", ["Asha Verma"])
    assert "Asha" not in t and "98765" not in t and "13.5 g/dL" in t
