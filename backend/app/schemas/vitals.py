"""Request/response schemas for the vitals API."""
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class VitalsCreate(BaseModel):
    heart_rate: int | None = Field(default=None, ge=20, le=250)
    bp_systolic: int | None = Field(default=None, ge=50, le=260)
    bp_diastolic: int | None = Field(default=None, ge=30, le=180)
    spo2: int | None = Field(default=None, ge=50, le=100)
    temperature: float | None = Field(default=None, ge=30, le=45)
    blood_sugar: int | None = Field(default=None, ge=10, le=900)
    respiration: int | None = Field(default=None, ge=4, le=80)
    on_oxygen: bool = False
    consciousness: Literal["alert", "confusion", "voice", "pain", "unresponsive"] = "alert"


class News2Info(BaseModel):
    score: int
    band: str
    complete: bool
    missing: list[str]
    parts: dict
    response: str
    monitoring_frequency: str


class VitalsResponse(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    heart_rate: int | None
    bp_systolic: int | None
    bp_diastolic: int | None
    spo2: int | None
    temperature: float | None
    blood_sugar: int | None
    respiration: int | None
    on_oxygen: bool
    consciousness: str
    news2_score: int | None
    news2_band: str | None
    recorded_at: datetime

    model_config = {"from_attributes": True}


class VitalsRecorded(BaseModel):
    vitals: VitalsResponse
    news2: News2Info
    alert_raised: bool


class AlertResponse(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    trigger_vital: str
    threshold: float
    message: str
    sent_via: str
    sent_at: datetime

    model_config = {"from_attributes": True}


class BoardRow(BaseModel):
    patient_id: uuid.UUID
    full_name: str
    news2_score: int | None
    news2_band: str | None
    heart_rate: int | None
    spo2: int | None
    bp_systolic: int | None
    temperature: float | None
    recorded_at: datetime
