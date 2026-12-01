"""
NEWS2 (Royal College of Physicians, 2017) — the standard early-warning score used by nurses
to spot deteriorating patients. Pure arithmetic, no AI. SpO2 'Scale 1' only (Scale 2 is for
patients with confirmed hypercapnic respiratory failure and must be chosen by a clinician).
"""

CONSCIOUSNESS = ("alert", "confusion", "voice", "pain", "unresponsive")


def _band(v, table):
    for lo, hi, pts in table:
        if (lo is None or v >= lo) and (hi is None or v <= hi):
            return pts
    return 0


def compute_news2(resp_rate=None, spo2=None, on_oxygen=False, systolic_bp=None, pulse=None,
                  consciousness="alert", temperature=None) -> dict:
    parts: dict[str, int | None] = {}
    parts["respiration"] = None if resp_rate is None else _band(resp_rate, [(None, 8, 3), (9, 11, 1), (12, 20, 0), (21, 24, 2), (25, None, 3)])
    parts["spo2"] = None if spo2 is None else _band(spo2, [(None, 91, 3), (92, 93, 2), (94, 95, 1), (96, None, 0)])
    parts["oxygen"] = 2 if on_oxygen else 0
    parts["systolic_bp"] = None if systolic_bp is None else _band(systolic_bp, [(None, 90, 3), (91, 100, 2), (101, 110, 1), (111, 219, 0), (220, None, 3)])
    parts["pulse"] = None if pulse is None else _band(pulse, [(None, 40, 3), (41, 50, 1), (51, 90, 0), (91, 110, 1), (111, 130, 2), (131, None, 3)])
    parts["consciousness"] = 0 if (consciousness or "alert") == "alert" else 3
    parts["temperature"] = None if temperature is None else _band(temperature, [(None, 35.0, 3), (35.1, 36.0, 1), (36.1, 38.0, 0), (38.1, 39.0, 1), (39.1, None, 2)])

    scored = {k: v for k, v in parts.items() if v is not None}
    total = sum(scored.values())
    missing = [k for k, v in parts.items() if v is None]
    single_three = any(v == 3 for v in scored.values())

    if total >= 7:
        band, response, freq = "high", "Emergency response: continuous monitoring and immediate escalation to the emergency/critical-care team.", "Continuous"
    elif total >= 5:
        band, response, freq = "medium", "Urgent response: urgent review by a clinician competent in acute illness assessment.", "At least hourly"
    elif single_three:
        band, response, freq = "low_medium", "A single parameter scored 3: urgent ward-based response — inform the nurse-in-charge for clinical review.", "At least hourly"
    elif total >= 1:
        band, response, freq = "low", "Ward-based response: the registered nurse decides whether to increase monitoring.", "At least every 4–6 hours"
    else:
        band, response, freq = "low", "Routine monitoring.", "At least every 12 hours"

    return {"score": total, "band": band, "parts": parts, "complete": not missing, "missing": missing,
            "response": response, "monitoring_frequency": freq,
            "needs_alert": band in ("medium", "high", "low_medium")}
