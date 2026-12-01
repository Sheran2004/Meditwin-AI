"""Schemas for the blood-test workflow."""
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import CleanLine


class LabOrderCreate(BaseModel):
    patient_id: uuid.UUID
    panels: list[str] = Field(min_length=1, max_length=8)
    priority: Literal["routine", "urgent"] = "routine"
    referring_doctor: CleanLine | None = Field(default=None, description="Free text, 120 characters at most: who asked for the test")


class ResultEntry(BaseModel):
    code: str = Field(max_length=20)
    value: float = Field(ge=-1e6, le=1e9)
    unit: str | None = Field(default=None, max_length=30)


class ResultsSubmit(BaseModel):
    results: list[ResultEntry] = Field(min_length=1, max_length=60)


class ResultPatch(BaseModel):
    value: float | None = Field(default=None, ge=-1e6, le=1e9)
    unit: str | None = Field(default=None, max_length=30)
    verified: bool | None = None


class CollectRequest(BaseModel):
    confirm_name: str = Field(min_length=2, max_length=255)
    confirm_dob: date | None = None
    skip_reason: str | None = Field(default=None, max_length=200, description="Only when the patient has no date of birth on file")


class ScanRequest(BaseModel):
    accession_no: str = Field(min_length=3, max_length=40)


class AmendRequest(BaseModel):
    reason: str = Field(min_length=10, max_length=500)


class DraftRequest(BaseModel):
    language: Literal["en", "hi"] = "en"


class ExplanationItem(BaseModel):
    code: str
    text: str = Field(max_length=800)


class ReleaseRequest(BaseModel):
    summary: str | None = Field(default=None, max_length=2000)
    items: list[ExplanationItem] = []
    when_to_seek_care: str | None = Field(default=None, max_length=800)
    language: Literal["en", "hi"] = "en"
    acknowledge_critical: bool = False


class ResultOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    value: float
    unit: str
    reported_value: float
    reported_unit: str
    low: float | None
    high: float | None
    ref_text: str
    flag: str
    severity: int
    interpretation: str | None
    notes: list
    delta: dict | None
    source: str
    verified: bool

    model_config = {"from_attributes": True}


class LabOrderOut(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str | None = None
    panels: list[str]
    priority: str
    status: str
    has_critical: bool
    created_at: datetime
    collected_at: datetime | None
    released_at: datetime | None
    accession_no: str | None = None
    referring_doctor: str | None = None
    sample_verified: bool = False
    version: int = 1
    amended_at: datetime | None = None
    amend_reason: str | None = None
    n_results: int = 0
    n_unverified: int = 0
    results: list[ResultOut] | None = None
    calculated: list[dict] | None = None
    ai_draft: dict | None = None
    explanation: dict | None = None
    unconfirmed_ranges: list[str] = []
