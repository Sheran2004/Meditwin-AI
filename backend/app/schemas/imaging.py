"""Schemas for the imaging workflow."""
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import CleanLine


class StudyCreate(BaseModel):
    patient_id: uuid.UUID
    modality: Literal["xray", "ct", "mri", "ultrasound"]
    body_part: Literal["chest", "abdomen", "pelvis", "head", "spine", "extremity", "other"]
    priority: Literal["routine", "urgent"] = "routine"
    indication: str | None = Field(default=None, max_length=500)
    referring_doctor: CleanLine | None = None


class ScreeningSubmit(BaseModel):
    answers: dict[str, bool]


class OverrideRequest(BaseModel):
    reason: str = Field(min_length=10, max_length=500)


class StudyRelease(BaseModel):
    tech_notes: str | None = Field(default=None, max_length=2000)
    acknowledge_retake: bool = False


class StudyOut(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str | None = None
    modality: str
    body_part: str
    priority: str
    indication: str | None
    referring_doctor: str | None = None
    status: str
    screening: dict | None
    screening_status: str | None
    override_reason: str | None
    has_image: bool
    image_kind: str | None
    qc: dict | None
    ai: dict | None
    ai_flagged: bool
    est_dose_msv: float
    tech_notes: str | None
    patient_summary: str | None
    created_at: datetime
    imaged_at: datetime | None
    released_at: datetime | None
    prep_instructions: dict


class PatientStudyOut(BaseModel):
    id: uuid.UUID
    modality: str
    body_part: str
    status: str
    priority: str
    created_at: datetime
    released_at: datetime | None
    prep_instructions: dict
    patient_summary: str | None = None
    est_dose_msv: float | None = None
    has_image: bool = False
