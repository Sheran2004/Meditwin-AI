"""
Deterministic blood-test evaluation. No AI involved here.

Given an analyte + value (+ patient sex/age + optional previous result) it returns:
  flag (normal/low/high/critical_low/critical_high/implausible), severity, a short
  interpretation for well-known thresholds, and delta-check information.
The AI layer only *explains* these results in plain language afterwards.
"""
from datetime import datetime

from app.rules.reference_ranges import BY_CODE, Analyte

SEV_NORMAL, SEV_ABNORMAL, SEV_CRITICAL, SEV_IMPLAUSIBLE = 0, 1, 2, 3


def normalize_unit(u: str | None) -> str:
    return (u or "").strip().lower().replace("µ", "u").replace("μ", "u").replace(" ", "")


def _range_for(a: Analyte, sex: str | None) -> tuple[tuple, str | None]:
    """Returns ((low, high), note). Falls back to the widest range when sex is unknown."""
    if "ANY" in a.ranges:
        return a.ranges["ANY"], None
    if sex in a.ranges:
        return a.ranges[sex], None
    lows = [r[0] for r in a.ranges.values()]
    highs = [r[1] for r in a.ranges.values()]
    low = None if any(l is None for l in lows) else min(lows)
    high = None if any(h is None for h in highs) else max(highs)
    return (low, high), "Sex not recorded — widest of the male/female ranges used."


def _fmt(x: float | None) -> str:
    return "" if x is None else (str(int(x)) if float(x).is_integer() else str(x))


def _ref_text(low, high, unit) -> str:
    if low is None and high is None:
        return "—"
    if low is None:
        return f"< {_fmt(high)} {unit}".strip()
    if high is None:
        return f"> {_fmt(low)} {unit}".strip()
    return f"{_fmt(low)} – {_fmt(high)} {unit}".strip()


def interpret(code: str, v: float) -> str | None:
    """Well-known guideline categories (ADA glucose/HbA1c, NCEP lipids, vitamin D)."""
    if code == "FBS":
        if v < 70: return "Low glucose"
        if v < 100: return None
        if v < 126: return "In the prediabetes range (impaired fasting glucose)"
        return "In the diabetes range — needs confirmation by repeat testing"
    if code == "HBA1C":
        if v < 5.7: return None
        if v < 6.5: return "In the prediabetes range"
        return "In the diabetes range — needs confirmation"
    if code == "TC":
        if v < 200: return None
        return "Borderline high" if v < 240 else "High"
    if code == "LDL":
        if v < 100: return None
        if v < 130: return "Near optimal"
        if v < 160: return "Borderline high"
        return "High" if v < 190 else "Very high"
    if code == "TG":
        if v < 150: return None
        if v < 200: return "Borderline high"
        return "High" if v < 500 else "Very high"
    if code == "VITD":
        if v < 20: return "Deficient"
        if v < 30: return "Insufficient"
        return "Possibly excessive" if v > 100 else None
    return None


def evaluate(code: str, value: float, unit: str | None = None, sex: str | None = None,
             prev: dict | None = None, analyte: Analyte | None = None) -> dict:
    """prev = {"value": float, "at": datetime} of the patient's previous result for this analyte."""
    a = analyte or BY_CODE[code]
    notes: list[str] = []
    reported_value, reported_unit = value, unit or a.unit

    nu = normalize_unit(unit)
    canon = {normalize_unit(a.unit), *[normalize_unit(x) for x in a.same_units]}
    if nu and nu not in canon:
        conv = {normalize_unit(k): f for k, f in a.conversions.items()}
        if nu in conv:
            value = round(value * conv[nu], 3)
            notes.append(f"Converted from {unit} to {a.unit}.")
        else:
            notes.append(f"Unit '{unit}' not recognised for {a.name} (expected {a.unit}) — verify before releasing.")
    elif not nu:
        notes.append(f"No unit given — assumed {a.unit}.")

    (low, high), sex_note = _range_for(a, sex)
    if sex_note:
        notes.append(sex_note)

    result = {
        "code": code, "name": a.name, "value": value, "unit": a.unit,
        "reported_value": reported_value, "reported_unit": reported_unit,
        "low": low, "high": high, "ref_text": _ref_text(low, high, a.unit),
        "flag": "normal", "severity": SEV_NORMAL, "interpretation": None,
        "notes": notes, "delta": None,
    }

    if value < a.plaus_min or value > a.plaus_max:
        result.update(flag="implausible", severity=SEV_IMPLAUSIBLE)
        notes.append("Value is physiologically implausible — likely a typing/OCR/unit error. Re-check the source.")
        return result

    if a.crit_low is not None and value < a.crit_low:
        result.update(flag="critical_low", severity=SEV_CRITICAL)
    elif a.crit_high is not None and value > a.crit_high:
        result.update(flag="critical_high", severity=SEV_CRITICAL)
    elif low is not None and value < low:
        result.update(flag="low", severity=SEV_ABNORMAL)
    elif high is not None and value > high:
        result.update(flag="high", severity=SEV_ABNORMAL)
    result["interpretation"] = interpret(code, value)

    if prev and prev.get("value") not in (None, 0):
        pct = abs(value - prev["value"]) / abs(prev["value"]) * 100
        at = prev.get("at")
        result["delta"] = {
            "previous_value": prev["value"],
            "previous_at": at.isoformat() if isinstance(at, datetime) else at,
            "pct_change": round(pct, 1),
            "flagged": pct > a.delta_pct,
        }
        if pct > a.delta_pct:
            notes.append(f"Changed {pct:.0f}% from the previous result — confirm the sample/patient identity "
                         f"(delta check) or confirm a real clinical change.")
    return result


# ---------------- calculated values ----------------

def egfr_ckd_epi_2021(creat_mg_dl: float, age: float, sex: str) -> float:
    """CKD-EPI 2021 (race-free) creatinine equation."""
    female = sex == "F"
    kappa = 0.7 if female else 0.9
    alpha = -0.241 if female else -0.302
    egfr = 142 * (min(creat_mg_dl / kappa, 1) ** alpha) * (max(creat_mg_dl / kappa, 1) ** -1.200) * (0.9938 ** age)
    return egfr * 1.012 if female else egfr


def ckd_stage(egfr: float) -> str:
    if egfr >= 90: return "G1"
    if egfr >= 60: return "G2"
    if egfr >= 45: return "G3a"
    if egfr >= 30: return "G3b"
    if egfr >= 15: return "G4"
    return "G5"


def calculated_values(values: dict[str, float], age: float | None, sex: str | None) -> list[dict]:
    """values = {code: canonical-unit value}. Returns derived values (eGFR, non-HDL, anaemia pattern...)."""
    out: list[dict] = []
    if "CREAT" in values and age is not None and sex in ("M", "F"):
        e = egfr_ckd_epi_2021(values["CREAT"], age, sex)
        out.append({"code": "EGFR", "name": "eGFR (CKD-EPI 2021)", "value": round(e, 1), "unit": "mL/min/1.73m²",
                    "interpretation": f"Kidney function category {ckd_stage(e)}"
                    + (" — below 60 for 3+ months would indicate chronic kidney disease; a single value is not a diagnosis." if e < 60 else "")})
    if "TC" in values and "HDL" in values:
        out.append({"code": "NONHDL", "name": "Non-HDL cholesterol", "value": round(values["TC"] - values["HDL"], 1),
                    "unit": "mg/dL", "interpretation": None})
    if "LDL" not in values and all(k in values for k in ("TC", "HDL", "TG")) and values["TG"] < 400:
        ldl = values["TC"] - values["HDL"] - values["TG"] / 5
        out.append({"code": "LDL_CALC", "name": "LDL cholesterol (Friedewald, calculated)", "value": round(ldl, 1),
                    "unit": "mg/dL", "interpretation": interpret("LDL", ldl)})
    if "HGB" in values and "MCV" in values and age is not None:
        low_hb = values["HGB"] < (12.0 if sex == "F" else 13.0)
        if low_hb:
            mcv = values["MCV"]
            kind = "microcytic" if mcv < 80 else ("macrocytic" if mcv > 100 else "normocytic")
            out.append({"code": "ANAEMIA_PATTERN", "name": "Anaemia pattern", "value": kind, "unit": "",
                        "interpretation": f"Low haemoglobin with {kind} red cells (MCV {mcv} fL). A pattern, not a diagnosis."})
    return out
