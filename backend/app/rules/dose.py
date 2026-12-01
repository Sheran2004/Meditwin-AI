"""
Radiation 'dose passport'. Uses TYPICAL effective doses per exam type (mSv) from commonly
published reference tables — for communicating cumulative exposure to patients, NOT an
individual dose measurement. MRI and ultrasound use no ionising radiation (0 mSv).
"""
TYPICAL_DOSE_MSV: dict[tuple[str, str], float] = {
    ("xray", "chest"): 0.1, ("xray", "abdomen"): 0.7, ("xray", "pelvis"): 0.6, ("xray", "head"): 0.07,
    ("xray", "spine"): 1.5, ("xray", "extremity"): 0.001, ("xray", "other"): 0.5,
    ("ct", "head"): 2.0, ("ct", "chest"): 7.0, ("ct", "abdomen"): 8.0, ("ct", "pelvis"): 6.0,
    ("ct", "spine"): 6.0, ("ct", "extremity"): 0.1, ("ct", "other"): 5.0,
}
NATURAL_BACKGROUND_MSV_PER_YEAR = 2.4  # world average


def estimate_dose_msv(modality: str, body_part: str) -> float:
    if modality in ("mri", "ultrasound"):
        return 0.0
    return TYPICAL_DOSE_MSV.get((modality, body_part), TYPICAL_DOSE_MSV.get((modality, "other"), 0.0))


def days_of_background(msv: float) -> float:
    return round(msv / NATURAL_BACKGROUND_MSV_PER_YEAR * 365, 1)
