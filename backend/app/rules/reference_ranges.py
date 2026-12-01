"""
Reference ranges for common blood tests.

IMPORTANT: these are *typical adult defaults* (Indian-lab-style units) so the
app works out of the box. Every lab has its own validated ranges and critical
("panic") limits — the lab in-charge must review and adjust this table before
real use. Nothing in here is invented by an AI model: flags are computed from
this table by plain code (see lab_engine.py), the LLM is never asked to decide
whether a value is normal.

Range tuple = (low, high); None means "no limit on that side".
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Analyte:
    code: str
    name: str
    unit: str                       # canonical unit
    panel: str
    ranges: dict                    # {"M": (lo, hi), "F": (lo, hi)} or {"ANY": (lo, hi)}
    crit_low: float | None = None   # critical / panic limits
    crit_high: float | None = None
    plaus_min: float = 0.0          # physiologically impossible outside this -> likely entry/OCR error
    plaus_max: float = 1e9
    delta_pct: float = 40.0         # % change vs previous result that triggers a delta check
    aliases: tuple = ()
    same_units: tuple = ()          # other spellings of the canonical unit (normalised)
    conversions: dict = field(default_factory=dict)  # normalised unit -> multiplier to canonical


def _a(**kw) -> Analyte:
    return Analyte(**kw)


ANALYTES: list[Analyte] = [
    # ---- CBC ----
    _a(code="HGB", name="Haemoglobin", unit="g/dL", panel="CBC", ranges={"M": (13.0, 17.0), "F": (12.0, 15.0)},
       crit_low=7.0, crit_high=20.0, plaus_min=1, plaus_max=30, delta_pct=25,
       aliases=("hb", "hgb", "haemoglobin", "hemoglobin"), same_units=("gm/dl", "g/dl", "gms/dl"), conversions={"g/l": 0.1}),
    _a(code="RBC", name="RBC count", unit="million/µL", panel="CBC", ranges={"M": (4.5, 5.5), "F": (3.8, 4.8)},
       plaus_min=0.5, plaus_max=10, delta_pct=25,
       aliases=("rbc", "red blood cell", "red blood cells", "total rbc count", "rbc count"),
       same_units=("million/ul", "10^6/ul", "10*6/ul", "mill/cumm", "million/cumm", "x10^6/ul", "m/ul")),
    _a(code="HCT", name="Haematocrit (PCV)", unit="%", panel="CBC", ranges={"M": (40.0, 50.0), "F": (36.0, 46.0)},
       plaus_min=5, plaus_max=75, delta_pct=25, aliases=("hct", "pcv", "haematocrit", "hematocrit", "packed cell volume"), same_units=("%",)),
    _a(code="MCV", name="MCV", unit="fL", panel="CBC", ranges={"ANY": (80.0, 100.0)}, plaus_min=40, plaus_max=160, delta_pct=15,
       aliases=("mcv", "mean corpuscular volume"), same_units=("fl",)),
    _a(code="MCH", name="MCH", unit="pg", panel="CBC", ranges={"ANY": (27.0, 32.0)}, plaus_min=10, plaus_max=50, delta_pct=15,
       aliases=("mch", "mean corpuscular hemoglobin", "mean corpuscular haemoglobin"), same_units=("pg",)),
    _a(code="WBC", name="WBC count", unit="×10³/µL", panel="CBC", ranges={"ANY": (4.0, 11.0)}, crit_low=2.0, crit_high=30.0,
       plaus_min=0.1, plaus_max=500, delta_pct=60,
       aliases=("wbc", "tlc", "total leucocyte count", "total leukocyte count", "white blood cell", "white blood cells", "wbc count"),
       same_units=("10^3/ul", "x10^3/ul", "10*3/ul", "thou/ul", "k/ul", "×10³/µl", "x10³/ul", "10³/ul"),
       conversions={"/cumm": 0.001, "/mm3": 0.001, "/ul": 0.001, "cells/ul": 0.001, "cells/cumm": 0.001, "cumm": 0.001}),
    _a(code="PLT", name="Platelet count", unit="×10³/µL", panel="CBC", ranges={"ANY": (150.0, 410.0)}, crit_low=20.0, crit_high=1000.0,
       plaus_min=1, plaus_max=3000, delta_pct=50,
       aliases=("plt", "platelets", "platelet count", "platelet"),
       same_units=("10^3/ul", "x10^3/ul", "10*3/ul", "thou/ul", "k/ul", "×10³/µl", "x10³/ul", "10³/ul"),
       conversions={"lakh/cumm": 100.0, "lakhs/cumm": 100.0, "lac/cumm": 100.0, "/cumm": 0.001, "/mm3": 0.001, "/ul": 0.001}),
    # ---- Lipid profile ----
    _a(code="TC", name="Total cholesterol", unit="mg/dL", panel="LIPID", ranges={"ANY": (None, 200.0)}, plaus_min=20, plaus_max=1500, delta_pct=40,
       aliases=("cholesterol", "total cholesterol", "serum cholesterol", "t. cholesterol"), same_units=("mg/dl",), conversions={"mmol/l": 38.67}),
    _a(code="LDL", name="LDL cholesterol", unit="mg/dL", panel="LIPID", ranges={"ANY": (None, 100.0)}, plaus_min=5, plaus_max=1000, delta_pct=50,
       aliases=("ldl", "ldl cholesterol", "ldl-c", "ldl cholesterol direct", "ldl cholesterol calculated"), same_units=("mg/dl",), conversions={"mmol/l": 38.67}),
    _a(code="HDL", name="HDL cholesterol", unit="mg/dL", panel="LIPID", ranges={"M": (40.0, None), "F": (50.0, None)}, plaus_min=3, plaus_max=250, delta_pct=50,
       aliases=("hdl", "hdl cholesterol", "hdl-c"), same_units=("mg/dl",), conversions={"mmol/l": 38.67}),
    _a(code="TG", name="Triglycerides", unit="mg/dL", panel="LIPID", ranges={"ANY": (None, 150.0)}, plaus_min=10, plaus_max=5000, delta_pct=80,
       aliases=("tg", "triglycerides", "triglyceride", "serum triglycerides"), same_units=("mg/dl",), conversions={"mmol/l": 88.57}),
    # ---- Diabetes ----
    _a(code="FBS", name="Fasting glucose", unit="mg/dL", panel="DIABETES", ranges={"ANY": (70.0, 99.0)}, crit_low=40.0, crit_high=500.0,
       plaus_min=10, plaus_max=1500, delta_pct=60,
       aliases=("fasting blood sugar", "fbs", "fasting glucose", "glucose fasting", "fbg", "blood sugar fasting", "glucose (fasting)", "glucose, fasting"),
       same_units=("mg/dl",), conversions={"mmol/l": 18.016}),
    _a(code="HBA1C", name="HbA1c", unit="%", panel="DIABETES", ranges={"ANY": (4.0, 5.6)}, plaus_min=2, plaus_max=20, delta_pct=30,
       aliases=("hba1c", "a1c", "glycosylated hemoglobin", "glycated haemoglobin", "glycated hemoglobin", "glycosylated haemoglobin", "hb a1c"), same_units=("%",)),
    # ---- Kidney ----
    _a(code="CREAT", name="Creatinine", unit="mg/dL", panel="KFT", ranges={"M": (0.7, 1.3), "F": (0.6, 1.1)}, plaus_min=0.1, plaus_max=25, delta_pct=50,
       aliases=("creatinine", "serum creatinine", "creat", "s. creatinine"), same_units=("mg/dl",), conversions={"umol/l": 1 / 88.4, "µmol/l": 1 / 88.4}),
    _a(code="UREA", name="Urea", unit="mg/dL", panel="KFT", ranges={"ANY": (17.0, 43.0)}, plaus_min=2, plaus_max=500, delta_pct=60,
       aliases=("urea", "blood urea", "serum urea"), same_units=("mg/dl",)),
    _a(code="UA", name="Uric acid", unit="mg/dL", panel="KFT", ranges={"M": (3.5, 7.2), "F": (2.6, 6.0)}, plaus_min=0.5, plaus_max=25, delta_pct=50,
       aliases=("uric acid", "serum uric acid"), same_units=("mg/dl",)),
    # ---- Liver ----
    _a(code="ALT", name="ALT (SGPT)", unit="U/L", panel="LFT", ranges={"ANY": (7.0, 56.0)}, plaus_min=1, plaus_max=10000, delta_pct=100,
       aliases=("alt", "sgpt", "alanine aminotransferase", "alt (sgpt)"), same_units=("u/l", "iu/l")),
    _a(code="AST", name="AST (SGOT)", unit="U/L", panel="LFT", ranges={"ANY": (10.0, 40.0)}, plaus_min=1, plaus_max=10000, delta_pct=100,
       aliases=("ast", "sgot", "aspartate aminotransferase", "ast (sgot)"), same_units=("u/l", "iu/l")),
    _a(code="ALP", name="Alkaline phosphatase", unit="U/L", panel="LFT", ranges={"ANY": (44.0, 147.0)}, plaus_min=5, plaus_max=5000, delta_pct=100,
       aliases=("alp", "alkaline phosphatase"), same_units=("u/l", "iu/l")),
    _a(code="TBIL", name="Total bilirubin", unit="mg/dL", panel="LFT", ranges={"ANY": (0.2, 1.2)}, plaus_min=0.01, plaus_max=60, delta_pct=100,
       aliases=("total bilirubin", "bilirubin total", "t bil", "bilirubin", "bilirubin (total)"), same_units=("mg/dl",), conversions={"umol/l": 0.0585, "µmol/l": 0.0585}),
    # ---- Thyroid ----
    _a(code="TSH", name="TSH", unit="mIU/L", panel="THYROID", ranges={"ANY": (0.4, 4.5)}, plaus_min=0.001, plaus_max=500, delta_pct=100,
       aliases=("tsh", "thyroid stimulating hormone"), same_units=("miu/l", "uiu/ml", "µiu/ml", "uiu/l")),
    # ---- Electrolytes ----
    _a(code="NA", name="Sodium", unit="mmol/L", panel="ELEC", ranges={"ANY": (135.0, 145.0)}, crit_low=120.0, crit_high=160.0, plaus_min=80, plaus_max=200, delta_pct=8,
       aliases=("sodium", "na", "serum sodium", "na+"), same_units=("mmol/l", "meq/l")),
    _a(code="K", name="Potassium", unit="mmol/L", panel="ELEC", ranges={"ANY": (3.5, 5.1)}, crit_low=2.5, crit_high=6.5, plaus_min=1, plaus_max=12, delta_pct=25,
       aliases=("potassium", "k", "serum potassium", "k+"), same_units=("mmol/l", "meq/l")),
    _a(code="CL", name="Chloride", unit="mmol/L", panel="ELEC", ranges={"ANY": (98.0, 107.0)}, plaus_min=50, plaus_max=150, delta_pct=10,
       aliases=("chloride", "cl", "serum chloride", "cl-"), same_units=("mmol/l", "meq/l")),
    _a(code="CA", name="Calcium (total)", unit="mg/dL", panel="ELEC", ranges={"ANY": (8.5, 10.5)}, crit_low=6.5, crit_high=13.0, plaus_min=2, plaus_max=25, delta_pct=20,
       aliases=("calcium", "total calcium", "serum calcium", "calcium total"), same_units=("mg/dl",), conversions={"mmol/l": 4.008}),
    # ---- Vitamins ----
    _a(code="VITD", name="Vitamin D (25-OH)", unit="ng/mL", panel="VIT", ranges={"ANY": (30.0, 100.0)}, plaus_min=1, plaus_max=500, delta_pct=80,
       aliases=("vitamin d", "25-oh vitamin d", "25 hydroxy vitamin d", "vit d", "25(oh) vitamin d", "vitamin d 25 hydroxy", "vitamin d total"),
       same_units=("ng/ml",), conversions={"nmol/l": 0.4006}),
    _a(code="B12", name="Vitamin B12", unit="pg/mL", panel="VIT", ranges={"ANY": (200.0, 900.0)}, plaus_min=20, plaus_max=10000, delta_pct=80,
       aliases=("vitamin b12", "b12", "cyanocobalamin", "vit b12"), same_units=("pg/ml", "ng/l")),
]

BY_CODE: dict[str, Analyte] = {a.code: a for a in ANALYTES}

PANELS: dict[str, dict] = {
    "CBC": {"name": "Complete blood count", "codes": ["HGB", "RBC", "HCT", "MCV", "MCH", "WBC", "PLT"]},
    "LIPID": {"name": "Lipid profile", "codes": ["TC", "LDL", "HDL", "TG"]},
    "DIABETES": {"name": "Diabetes (glucose + HbA1c)", "codes": ["FBS", "HBA1C"]},
    "KFT": {"name": "Kidney function", "codes": ["CREAT", "UREA", "UA"]},
    "LFT": {"name": "Liver function", "codes": ["ALT", "AST", "ALP", "TBIL"]},
    "THYROID": {"name": "Thyroid (TSH)", "codes": ["TSH"]},
    "ELEC": {"name": "Electrolytes + calcium", "codes": ["NA", "K", "CL", "CA"]},
    "VIT": {"name": "Vitamin D + B12", "codes": ["VITD", "B12"]},
}


# ---- extended catalogue (kept in its own file; merged here so everything else keeps using ANALYTES / BY_CODE / PANELS) ----
def _merge_extra() -> None:
    from app.rules.catalogue_extra import EXTRA, NEW_PANELS, PANEL_ADDITIONS
    ANALYTES.extend(EXTRA)
    BY_CODE.update({a.code: a for a in EXTRA})
    for panel, codes in PANEL_ADDITIONS.items():
        PANELS[panel]["codes"].extend(codes)
    PANELS.update({k: {"name": v["name"], "codes": list(v["codes"])} for k, v in NEW_PANELS.items()})


def _norm(s: str) -> str:
    return " ".join(s.lower().replace("_", " ").replace(".", " ").replace(",", " ").replace("-", " ").split())


ALIAS_INDEX: dict[str, str] = {}
for _an in ANALYTES:
    ALIAS_INDEX[_norm(_an.name)] = _an.code
    ALIAS_INDEX[_norm(_an.code)] = _an.code
    for _al in _an.aliases:
        ALIAS_INDEX[_norm(_al)] = _an.code


def build_alias_index(analytes) -> dict[str, str]:
    idx: dict[str, str] = {}
    for an in analytes:
        idx[_norm(an.name)] = an.code
        idx[_norm(an.code)] = an.code
        for al in an.aliases:
            idx[_norm(al)] = an.code
    return idx


def resolve_in(index: dict[str, str], raw_name: str) -> str | None:
    import re
    n = _norm(raw_name or "")
    if n in index:
        return index[n]
    without_paren = _norm(re.sub(r"\(.*?\)", " ", raw_name or ""))
    return index.get(without_paren) if without_paren else None


def resolve_code(raw_name: str) -> str | None:
    """
    Map a name as printed on a report ('Hb', 'S. Creatinine', ...) to our analyte code.
    Exact alias match only (optionally ignoring a parenthesised suffix). We deliberately do NOT
    do fuzzy matching: 'Direct bilirubin' or 'VLDL cholesterol' must never be silently treated
    as 'Total bilirubin' / 'Total cholesterol'. Unknown names are shown to the technician as
    'unmapped' instead.
    """
    import re
    n = _norm(raw_name or "")
    if n in ALIAS_INDEX:
        return ALIAS_INDEX[n]
    without_paren = _norm(re.sub(r"\(.*?\)", " ", raw_name or ""))
    if without_paren and without_paren in ALIAS_INDEX:
        return ALIAS_INDEX[without_paren]
    return None


_merge_extra()
ALIAS_INDEX = build_alias_index(ANALYTES)
