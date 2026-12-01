"""
Pre-scan safety screening for the radiology technician. Deterministic rules based on widely
published MRI / CT / X-ray safety practice. The rules never "approve" a scan — they raise
flags (block / review / info) and a human technician decides, with an override that must
carry a written reason and is audit-logged. Facility protocols always take precedence.
"""

MODALITIES = ("xray", "ct", "mri", "ultrasound")
BODY_PARTS = ("chest", "abdomen", "pelvis", "head", "spine", "extremity", "other")
CONTRAST_MODALITIES = ("ct", "mri")

QUESTIONS: dict[str, list[dict]] = {
    "mri": [
        {"id": "pacemaker_icd", "text": "Pacemaker or implanted defibrillator (ICD)?"},
        {"id": "cochlear_implant", "text": "Cochlear (ear) implant?"},
        {"id": "eye_metal", "text": "Metal in or near the eye (or ever worked with metal grinding/welding without eye protection)?"},
        {"id": "aneurysm_clip", "text": "Brain aneurysm clip?"},
        {"id": "neurostimulator", "text": "Implanted nerve / spinal / deep-brain stimulator?"},
        {"id": "metal_fragments", "text": "Bullet, shrapnel or other metal fragments in the body?"},
        {"id": "insulin_pump", "text": "Insulin pump, drug-delivery patch or continuous glucose monitor worn?"},
        {"id": "unknown_implant", "text": "Any implant or device whose type is unknown (joint, stent, plate, valve)?"},
        {"id": "pregnant", "text": "Pregnant or possibly pregnant?"},
        {"id": "claustrophobia", "text": "Afraid of enclosed spaces (claustrophobia)?"},
        {"id": "tattoo", "text": "Large tattoos or permanent make-up?"},
        {"id": "contrast_planned", "text": "Is contrast (dye) planned for this scan?"},
        {"id": "contrast_reaction", "text": "Previous allergic reaction to contrast dye?"},
    ],
    "ct": [
        {"id": "pregnant", "text": "Pregnant or possibly pregnant?"},
        {"id": "contrast_planned", "text": "Is contrast (dye) planned for this scan?"},
        {"id": "contrast_reaction", "text": "Previous allergic reaction to contrast dye?"},
        {"id": "kidney_disease", "text": "Known kidney disease?"},
        {"id": "metformin", "text": "Taking metformin (diabetes medicine)?"},
        {"id": "hyperthyroid", "text": "Overactive thyroid (hyperthyroidism)?"},
    ],
    "xray": [
        {"id": "pregnant", "text": "Pregnant or possibly pregnant?"},
        {"id": "metal_on_body", "text": "Jewellery / metal / clothing fasteners near the area removed?"},
    ],
    "ultrasound": [
        {"id": "fasting_done", "text": "Fasting for 6–8 hours (abdominal scan)? (answer 'yes' if not applicable)"},
        {"id": "bladder_full", "text": "Bladder comfortably full (pelvic scan)? (answer 'yes' if not applicable)"},
    ],
}


def evaluate_screening(modality: str, answers: dict[str, bool], egfr: float | None = None) -> dict:
    """answers = {question_id: True/False}. egfr = latest eGFR on file (mL/min/1.73m²) or None."""
    findings: list[dict] = []

    def add(level, msg, qid=None):
        findings.append({"level": level, "message": msg, "question": qid})

    a = lambda k: bool(answers.get(k, False))
    contrast = a("contrast_planned")

    if modality == "mri":
        if a("pacemaker_icd"): add("block", "Pacemaker/ICD: do NOT scan unless the device is documented MR-conditional and the device-specific protocol is followed.", "pacemaker_icd")
        if a("cochlear_implant"): add("block", "Cochlear implant: scan only with manufacturer MR-conditional clearance.", "cochlear_implant")
        if a("eye_metal"): add("block", "Possible metal in/near the eye: needs orbit X-ray / clearance before MRI.", "eye_metal")
        if a("aneurysm_clip"): add("block", "Aneurysm clip: scan only if the clip model is documented MR-conditional.", "aneurysm_clip")
        if a("neurostimulator"): add("block", "Implanted stimulator: scan only with device-specific MR-conditional clearance.", "neurostimulator")
        if a("metal_fragments"): add("block", "Metal fragments in the body: needs imaging/clearance before MRI.", "metal_fragments")
        if a("insulin_pump"): add("review", "Insulin pump / CGM / patch must be removed before the scanner room — arrange alternative glucose management.", "insulin_pump")
        if a("unknown_implant"): add("review", "Unknown implant: obtain the implant card / operation record to confirm MR-conditional status.", "unknown_implant")
        if a("pregnant"): add("review", "Pregnancy: confirm the scan is necessary; avoid gadolinium contrast unless essential — follow facility policy.", "pregnant")
        if a("claustrophobia"): add("info", "Claustrophobia: explain the procedure, consider a short/open-bore option; any sedation needs a qualified prescriber.", "claustrophobia")
        if a("tattoo"): add("info", "Tattoos/permanent make-up can heat — warn the patient to report any warmth or burning.", "tattoo")
    elif modality == "ct":
        if a("pregnant"): add("review", "Pregnancy: confirm clinical justification and minimise dose (ALARA) per facility policy.", "pregnant")
        if a("hyperthyroid") and contrast: add("review", "Hyperthyroidism with iodinated contrast: check facility policy before proceeding.", "hyperthyroid")
        if a("metformin") and contrast: add("review", "Metformin with contrast: check kidney function and follow the facility's metformin-hold policy.", "metformin")
    elif modality == "xray":
        if a("pregnant"): add("review", "Possible pregnancy: confirm the exam is necessary and minimise dose (ALARA) per facility policy.", "pregnant")
        if "metal_on_body" in answers and not a("metal_on_body"): add("info", "Remove jewellery/metal near the area before exposure to avoid artefacts and a repeat exposure.", "metal_on_body")
    elif modality == "ultrasound":
        if "fasting_done" in answers and not a("fasting_done"): add("review", "Abdominal ultrasound normally needs 6–8 h fasting — consider rescheduling.", "fasting_done")
        if "bladder_full" in answers and not a("bladder_full"): add("review", "Pelvic ultrasound normally needs a full bladder — ask the patient to drink water and wait.", "bladder_full")

    if modality in CONTRAST_MODALITIES and contrast:
        if a("contrast_reaction"): add("review", "Previous contrast reaction: follow the facility's premedication / alternative-contrast protocol.", "contrast_reaction")
        if egfr is None:
            add("review", "Contrast planned but no recent eGFR on file — check kidney function per protocol before contrast.")
        elif egfr < 30:
            add("review", f"eGFR {egfr:.0f} (<30) with contrast: needs protocol review before giving contrast (kidney safety).")
        elif egfr < 45:
            add("info", f"eGFR {egfr:.0f} (30–44): follow the facility's hydration / risk protocol for contrast.")
        if modality == "ct" and a("kidney_disease") and (egfr is None or egfr >= 30):
            add("info", "Known kidney disease with contrast: follow kidney-protection protocol.")

    status = "blocked" if any(f["level"] == "block" for f in findings) else \
             "needs_review" if any(f["level"] == "review" for f in findings) else "clear"
    return {"status": status, "findings": findings, "egfr_used": egfr}


_PREP = {
    "mri": {
        "en": ["Remove all metal: jewellery, watch, hearing aids, belts, coins, keys, cards with magnetic strips.",
               "Tell the technologist about any implant, pacemaker, stent, clip or past surgery.",
               "Arrive 30 minutes early and change into a gown or metal-free clothing.",
               "The scan takes about 20–60 minutes and you must lie still. Ear protection is provided."],
        "hi": ["सभी धातु की चीज़ें उतार दें: गहने, घड़ी, सुनने की मशीन, बेल्ट, सिक्के, चाबियाँ, मैग्नेटिक स्ट्रिप वाले कार्ड।",
               "कोई इम्प्लांट, पेसमेकर, स्टेंट, क्लिप या पहले की सर्जरी हो तो टेक्नोलॉजिस्ट को ज़रूर बताएं।",
               "30 मिनट पहले पहुँचें और गाउन या बिना धातु वाले कपड़े पहनें।",
               "स्कैन में लगभग 20–60 मिनट लगते हैं और आपको स्थिर लेटना होगा। कानों की सुरक्षा दी जाएगी।"],
    },
    "ct": {
        "en": ["If contrast (dye) is planned, do not eat for 4–6 hours before the scan unless told otherwise. Water is fine.",
               "Bring previous reports and your medicine list.",
               "Tell the staff about allergies, kidney disease, diabetes medicines (such as metformin) and pregnancy.",
               "Remove metal objects from the area being scanned."],
        "hi": ["अगर कंट्रास्ट (डाई) लगना है तो स्कैन से 4–6 घंटे पहले कुछ न खाएं, जब तक अलग निर्देश न मिले। पानी पी सकते हैं।",
               "पुरानी रिपोर्टें और दवाइयों की सूची साथ लाएं।",
               "एलर्जी, किडनी की बीमारी, डायबिटीज़ की दवा (जैसे मेटफॉर्मिन) और गर्भावस्था के बारे में स्टाफ को बताएं।",
               "जिस हिस्से का स्कैन होना है वहाँ से धातु की चीज़ें हटा दें।"],
    },
    "xray": {
        "en": ["Remove jewellery and metal objects near the area being imaged.",
               "Tell the staff if you are or might be pregnant.",
               "Bring any previous X-rays or reports for this area."],
        "hi": ["जिस हिस्से का एक्स-रे होना है वहाँ से गहने और धातु की चीज़ें हटा दें।",
               "अगर आप गर्भवती हैं या हो सकती हैं तो स्टाफ को बताएं।",
               "इस हिस्से के पुराने एक्स-रे या रिपोर्ट साथ लाएं।"],
    },
    "ultrasound_abdomen": {
        "en": ["Do not eat or drink (except small sips of water) for 6–8 hours before an abdominal ultrasound."],
        "hi": ["पेट के अल्ट्रासाउंड से 6–8 घंटे पहले कुछ न खाएं-पिएं (थोड़ा पानी चलेगा)।"],
    },
    "ultrasound_pelvis": {
        "en": ["Drink about 1 litre of water 1 hour before the scan and do not pass urine — a full bladder is needed."],
        "hi": ["स्कैन से 1 घंटा पहले लगभग 1 लीटर पानी पिएं और पेशाब न करें — मूत्राशय भरा होना ज़रूरी है।"],
    },
    "ultrasound": {
        "en": ["Wear loose, comfortable clothing. Bring previous scan reports."],
        "hi": ["ढीले, आरामदायक कपड़े पहनें। पुरानी स्कैन रिपोर्ट साथ लाएं।"],
    },
}


def prep_instructions(modality: str, body_part: str) -> dict:
    key = modality
    if modality == "ultrasound" and body_part in ("abdomen", "pelvis"):
        key = f"ultrasound_{body_part}"
    return _PREP.get(key, _PREP.get(modality, {"en": [], "hi": []}))
