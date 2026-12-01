"""
More built-in tests (typical adult reference intervals, common Indian-lab units). Like the base catalogue these are DEFAULTS:
each lab must review them (Admin > Reference ranges) before relying on them. Labs can edit any range and add their own tests.
"""
from app.rules.reference_ranges import Analyte


def _mk(code, name, unit, panel, rng, aliases, *, cl=None, ch=None, pmin=0.0, pmax=1e9, delta=40.0, same=(), conv=None) -> Analyte:
    ranges = rng if isinstance(rng, dict) else {"ANY": rng}
    return Analyte(code=code, name=name, unit=unit, panel=panel, ranges=ranges, crit_low=cl, crit_high=ch, plaus_min=pmin, plaus_max=pmax,
                   delta_pct=delta, aliases=tuple(aliases), same_units=tuple(same), conversions=conv or {})


EXTRA: list[Analyte] = [
    # ---- CBC extras ----
    _mk("MCHC", "MCHC", "g/dL", "CBC", (32.0, 36.0), ["mchc", "mean corpuscular hemoglobin concentration", "mean corpuscular haemoglobin concentration"], pmin=15, pmax=45, delta=10, same=("g/dl", "gm/dl")),
    _mk("RDW", "RDW", "%", "CBC", (11.5, 14.5), ["rdw", "rdw-cv", "red cell distribution width", "rdw cv"], pmin=8, pmax=35, delta=30, same=("%",)),
    _mk("MPV", "MPV", "fL", "CBC", (7.5, 11.5), ["mpv", "mean platelet volume"], pmin=4, pmax=18, delta=30, same=("fl",)),
    _mk("NEUT", "Neutrophils", "%", "CBC", (40.0, 75.0), ["neutrophils", "neutrophil", "neutrophils %", "polymorphs", "neutrophil %", "segmented neutrophils"], pmin=0, pmax=100, delta=60, same=("%",)),
    _mk("LYMPH", "Lymphocytes", "%", "CBC", (20.0, 45.0), ["lymphocytes", "lymphocyte", "lymphocytes %", "lymphocyte %"], pmin=0, pmax=100, delta=60, same=("%",)),
    _mk("MONO", "Monocytes", "%", "CBC", (2.0, 10.0), ["monocytes", "monocyte", "monocytes %", "monocyte %"], pmin=0, pmax=100, delta=80, same=("%",)),
    _mk("EOS", "Eosinophils", "%", "CBC", (1.0, 6.0), ["eosinophils", "eosinophil", "eosinophils %", "eosinophil %"], pmin=0, pmax=100, delta=100, same=("%",)),
    _mk("BASO", "Basophils", "%", "CBC", (0.0, 2.0), ["basophils", "basophil", "basophils %", "basophil %"], pmin=0, pmax=100, delta=150, same=("%",)),
    _mk("ESR", "ESR", "mm/hr", "CBC", {"M": (0.0, 15.0), "F": (0.0, 20.0)}, ["esr", "erythrocyte sedimentation rate", "esr (westergren)"], pmin=0, pmax=150, delta=80, same=("mm/hr", "mm/h", "mm/1sthr", "mm/1st hr")),
    _mk("RETIC", "Reticulocyte count", "%", "CBC", (0.5, 2.5), ["reticulocytes", "reticulocyte count", "retic count"], pmin=0, pmax=30, delta=80, same=("%",)),
    # ---- Diabetes extras ----
    _mk("PPBS", "Post-prandial glucose", "mg/dL", "DIABETES", (None, 140.0), ["ppbs", "post prandial blood sugar", "post prandial glucose", "glucose pp", "pp blood sugar", "glucose (post prandial)", "blood sugar pp"], cl=40, ch=500, pmin=10, pmax=1500, delta=60, same=("mg/dl",), conv={"mmol/l": 18.016}),
    _mk("RBS", "Random glucose", "mg/dL", "DIABETES", (70.0, 140.0), ["rbs", "random blood sugar", "random glucose", "blood sugar random", "glucose random"], cl=40, ch=500, pmin=10, pmax=1500, delta=60, same=("mg/dl",), conv={"mmol/l": 18.016}),
    _mk("INSULIN", "Fasting insulin", "µIU/mL", "DIABETES", (2.0, 25.0), ["insulin", "fasting insulin", "insulin fasting", "serum insulin"], pmin=0.1, pmax=500, delta=80, same=("uiu/ml", "µiu/ml", "miu/l")),
    # ---- Lipid extras ----
    _mk("VLDL", "VLDL cholesterol", "mg/dL", "LIPID", (2.0, 30.0), ["vldl", "vldl cholesterol", "vldl-c"], pmin=1, pmax=500, delta=80, same=("mg/dl",)),
    _mk("TC_HDL", "Total cholesterol / HDL ratio", "ratio", "LIPID", (None, 5.0), ["tc/hdl ratio", "cholesterol/hdl ratio", "chol/hdl ratio", "total cholesterol hdl ratio", "tc hdl ratio"], pmin=0.5, pmax=30, delta=50, same=("ratio", "")),
    _mk("LDL_HDL", "LDL / HDL ratio", "ratio", "LIPID", (None, 3.5), ["ldl/hdl ratio", "ldl hdl ratio"], pmin=0.1, pmax=30, delta=50, same=("ratio", "")),
    # ---- Kidney / minerals ----
    _mk("BUN", "Blood urea nitrogen", "mg/dL", "KFT", (7.0, 20.0), ["bun", "blood urea nitrogen"], pmin=1, pmax=250, delta=60, same=("mg/dl",)),
    _mk("UACR", "Urine albumin / creatinine ratio", "mg/g", "KFT", (None, 30.0), ["uacr", "urine albumin creatinine ratio", "acr", "urine acr", "albumin creatinine ratio"], pmin=0, pmax=20000, delta=100, same=("mg/g", "mg/gm")),
    _mk("PHOS", "Phosphorus", "mg/dL", "ELEC", (2.5, 4.5), ["phosphorus", "phosphate", "inorganic phosphorus", "serum phosphorus", "serum phosphate"], cl=1.0, pmin=0.3, pmax=20, delta=40, same=("mg/dl",), conv={"mmol/l": 3.097}),
    _mk("MG", "Magnesium", "mg/dL", "ELEC", (1.7, 2.2), ["magnesium", "serum magnesium", "mg"], cl=1.0, ch=4.7, pmin=0.3, pmax=10, delta=40, same=("mg/dl",), conv={"mmol/l": 2.431, "meq/l": 1.215}),
    _mk("BICARB", "Bicarbonate", "mmol/L", "ELEC", (22.0, 29.0), ["bicarbonate", "hco3", "total co2", "serum bicarbonate", "bicarbonate (hco3)"], cl=10, ch=45, pmin=3, pmax=60, delta=30, same=("mmol/l", "meq/l")),
    # ---- Liver / proteins ----
    _mk("ALB", "Albumin", "g/dL", "LFT", (3.5, 5.0), ["albumin", "serum albumin"], pmin=0.5, pmax=8, delta=30, same=("g/dl", "gm/dl"), conv={"g/l": 0.1}),
    _mk("TP", "Total protein", "g/dL", "LFT", (6.0, 8.3), ["total protein", "serum total protein", "protein total"], pmin=2, pmax=14, delta=30, same=("g/dl", "gm/dl"), conv={"g/l": 0.1}),
    _mk("GLOB", "Globulin", "g/dL", "LFT", (2.0, 3.5), ["globulin", "serum globulin"], pmin=0.5, pmax=10, delta=40, same=("g/dl", "gm/dl"), conv={"g/l": 0.1}),
    _mk("AGR", "Albumin / globulin ratio", "ratio", "LFT", (1.0, 2.2), ["a/g ratio", "albumin globulin ratio", "albumin/globulin ratio", "a g ratio"], pmin=0.2, pmax=6, delta=40, same=("ratio", "")),
    _mk("DBIL", "Direct bilirubin", "mg/dL", "LFT", (0.0, 0.3), ["direct bilirubin", "bilirubin direct", "conjugated bilirubin", "bilirubin (direct)", "d bil"], pmin=0, pmax=40, delta=100, same=("mg/dl",), conv={"umol/l": 0.0585, "µmol/l": 0.0585}),
    _mk("IBIL", "Indirect bilirubin", "mg/dL", "LFT", (0.2, 0.8), ["indirect bilirubin", "bilirubin indirect", "unconjugated bilirubin", "bilirubin (indirect)", "i bil"], pmin=0, pmax=40, delta=100, same=("mg/dl",), conv={"umol/l": 0.0585, "µmol/l": 0.0585}),
    _mk("GGT", "GGT", "U/L", "LFT", {"M": (8.0, 61.0), "F": (5.0, 36.0)}, ["ggt", "gamma gt", "gamma glutamyl transferase", "gamma-gt", "ggtp", "gamma glutamyl transpeptidase"], pmin=1, pmax=3000, delta=100, same=("u/l", "iu/l")),
    # ---- Thyroid extras ----
    _mk("FT3", "Free T3", "pg/mL", "THYROID", (2.3, 4.2), ["free t3", "ft3", "free triiodothyronine", "t3 free"], pmin=0.2, pmax=30, delta=60, same=("pg/ml",), conv={"pmol/l": 0.651}),
    _mk("FT4", "Free T4", "ng/dL", "THYROID", (0.8, 1.8), ["free t4", "ft4", "free thyroxine", "t4 free"], pmin=0.1, pmax=10, delta=60, same=("ng/dl",), conv={"pmol/l": 0.0777}),
    _mk("T3", "Total T3", "ng/dL", "THYROID", (80.0, 200.0), ["total t3", "t3", "triiodothyronine", "t3 total"], pmin=10, pmax=1000, delta=60, same=("ng/dl",)),
    _mk("T4", "Total T4", "µg/dL", "THYROID", (5.1, 14.1), ["total t4", "t4", "thyroxine", "t4 total"], pmin=0.5, pmax=40, delta=60, same=("ug/dl", "µg/dl", "mcg/dl")),
    _mk("ATPO", "Anti-TPO antibodies", "IU/mL", "THYROID", (None, 35.0), ["anti tpo", "anti-tpo", "anti tpo antibodies", "tpo antibody", "anti thyroid peroxidase", "atpo"], pmin=0, pmax=10000, delta=150, same=("iu/ml", "u/ml")),
    # ---- Iron studies ----
    _mk("IRON", "Serum iron", "µg/dL", "IRON", {"M": (65.0, 175.0), "F": (50.0, 170.0)}, ["serum iron", "iron", "iron serum"], pmin=1, pmax=1000, delta=60, same=("ug/dl", "µg/dl", "mcg/dl"), conv={"umol/l": 5.585}),
    _mk("TIBC", "TIBC", "µg/dL", "IRON", (250.0, 450.0), ["tibc", "total iron binding capacity", "total iron-binding capacity"], pmin=50, pmax=900, delta=40, same=("ug/dl", "µg/dl", "mcg/dl")),
    _mk("TSAT", "Transferrin saturation", "%", "IRON", (20.0, 50.0), ["transferrin saturation", "iron saturation", "tsat", "transferrin sat", "% saturation"], pmin=1, pmax=100, delta=60, same=("%",)),
    _mk("FERR", "Ferritin", "ng/mL", "IRON", {"M": (24.0, 336.0), "F": (11.0, 307.0)}, ["ferritin", "serum ferritin"], pmin=1, pmax=10000, delta=80, same=("ng/ml", "µg/l", "ug/l")),
    # ---- Vitamins ----
    _mk("FOLATE", "Folate", "ng/mL", "VIT", (4.0, 20.0), ["folate", "folic acid", "serum folate", "vitamin b9"], pmin=0.5, pmax=60, delta=60, same=("ng/ml",), conv={"nmol/l": 0.4413}),
    # ---- Cardiac / inflammation ----
    _mk("CRP", "C-reactive protein", "mg/L", "CARDIAC", (None, 6.0), ["crp", "c reactive protein", "c-reactive protein", "crp quantitative"], pmin=0, pmax=600, delta=150, same=("mg/l",), conv={"mg/dl": 10.0}),
    _mk("HSCRP", "hs-CRP", "mg/L", "CARDIAC", (None, 3.0), ["hs-crp", "hscrp", "hs crp", "high sensitivity crp", "high sensitivity c-reactive protein"], pmin=0, pmax=300, delta=150, same=("mg/l",), conv={"mg/dl": 10.0}),
    _mk("LDH", "LDH", "U/L", "CARDIAC", (140.0, 280.0), ["ldh", "lactate dehydrogenase", "ldh total"], pmin=20, pmax=10000, delta=100, same=("u/l", "iu/l")),
    _mk("CPK", "Creatine kinase (CPK)", "U/L", "CARDIAC", {"M": (39.0, 308.0), "F": (26.0, 192.0)}, ["cpk", "ck", "creatine kinase", "ck total", "cpk total", "creatine phosphokinase"], pmin=5, pmax=100000, delta=150, same=("u/l", "iu/l")),
    _mk("HCY", "Homocysteine", "µmol/L", "CARDIAC", (5.0, 15.0), ["homocysteine", "serum homocysteine"], pmin=1, pmax=200, delta=80, same=("umol/l", "µmol/l")),
    # ---- Pancreas ----
    _mk("AMY", "Amylase", "U/L", "PANCREAS", (28.0, 100.0), ["amylase", "serum amylase"], pmin=2, pmax=5000, delta=150, same=("u/l", "iu/l")),
    _mk("LIP", "Lipase", "U/L", "PANCREAS", (13.0, 60.0), ["lipase", "serum lipase"], pmin=1, pmax=10000, delta=150, same=("u/l", "iu/l")),
    # ---- Coagulation ----
    _mk("PT", "Prothrombin time", "s", "COAG", (11.0, 13.5), ["pt", "prothrombin time", "pt (patient)", "prothrombin time (pt)"], pmin=5, pmax=200, delta=40, same=("s", "sec", "seconds")),
    _mk("INR", "INR", "ratio", "COAG", (0.8, 1.2), ["inr", "international normalized ratio", "international normalised ratio"], ch=5.0, pmin=0.5, pmax=15, delta=40, same=("ratio", "")),
    _mk("APTT", "aPTT", "s", "COAG", (25.0, 35.0), ["aptt", "ptt", "activated partial thromboplastin time", "apttt"], ch=100.0, pmin=10, pmax=300, delta=40, same=("s", "sec", "seconds")),
    _mk("DDIMER", "D-dimer", "µg/mL FEU", "COAG", (None, 0.5), ["d-dimer", "d dimer", "ddimer"], pmin=0, pmax=100, delta=150, same=("ug/ml feu", "µg/ml feu", "ug/ml", "µg/ml", "mg/l feu"), conv={"ng/ml": 0.001, "ng/ml feu": 0.001}),
    # ---- Hormones ----
    _mk("PRL", "Prolactin", "ng/mL", "HORMONE", {"M": (4.0, 15.0), "F": (4.0, 23.0)}, ["prolactin", "serum prolactin", "prl"], pmin=0.5, pmax=1000, delta=100, same=("ng/ml",)),
    _mk("TESTO", "Testosterone (total)", "ng/dL", "HORMONE", {"M": (270.0, 1070.0), "F": (15.0, 70.0)}, ["testosterone", "total testosterone", "serum testosterone", "testosterone total"], pmin=1, pmax=3000, delta=80, same=("ng/dl",)),
    _mk("CORT", "Cortisol (morning)", "µg/dL", "HORMONE", (6.0, 23.0), ["cortisol", "serum cortisol", "cortisol am", "cortisol (am)", "morning cortisol"], pmin=0.5, pmax=100, delta=100, same=("ug/dl", "µg/dl", "mcg/dl")),
    _mk("PSA", "PSA (total)", "ng/mL", "HORMONE", (None, 4.0), ["psa", "total psa", "prostate specific antigen", "psa total"], pmin=0, pmax=2000, delta=100, same=("ng/ml",)),
]

PANEL_ADDITIONS: dict[str, list[str]] = {
    "CBC": ["MCHC", "RDW", "MPV", "NEUT", "LYMPH", "MONO", "EOS", "BASO", "ESR", "RETIC"],
    "DIABETES": ["PPBS", "RBS", "INSULIN"], "LIPID": ["VLDL", "TC_HDL", "LDL_HDL"], "KFT": ["BUN", "UACR"],
    "ELEC": ["PHOS", "MG", "BICARB"], "LFT": ["DBIL", "IBIL", "GGT", "ALB", "TP", "GLOB", "AGR"],
    "THYROID": ["FT3", "FT4", "T3", "T4", "ATPO"], "VIT": ["FOLATE"],
}
NEW_PANELS: dict[str, dict] = {
    "IRON": {"name": "Iron studies", "codes": ["IRON", "TIBC", "TSAT", "FERR"]},
    "CARDIAC": {"name": "Cardiac and inflammation markers", "codes": ["CRP", "HSCRP", "LDH", "CPK", "HCY"]},
    "PANCREAS": {"name": "Pancreatic enzymes", "codes": ["AMY", "LIP"]},
    "COAG": {"name": "Coagulation", "codes": ["PT", "INR", "APTT", "DDIMER"]},
    "HORMONE": {"name": "Hormones (prolactin, testosterone, cortisol, PSA)", "codes": ["PRL", "TESTO", "CORT", "PSA"]},
}
