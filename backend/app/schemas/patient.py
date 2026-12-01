"""Request/response schemas for the patients API."""
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

Gender = Literal["male", "female", "other"]


class PatientCreate(BaseModel):
    date_of_birth: date | None = None
    gender: Gender | None = None
    blood_group: str | None = Field(default=None, max_length=5)
    height_cm: float | None = Field(default=None, ge=30, le=260)
    weight_kg: float | None = Field(default=None, ge=1, le=500)
    emergency_contact_name: str | None = Field(default=None, max_length=255)
    emergency_contact_phone: str | None = Field(default=None, max_length=20, description="E.164, e.g. +919876543210")
    ai_consent: bool = False


class PatientUpdate(BaseModel):
    date_of_birth: date | None = None
    gender: Gender | None = None
    blood_group: str | None = Field(default=None, max_length=5)
    height_cm: float | None = Field(default=None, ge=30, le=260)
    weight_kg: float | None = Field(default=None, ge=1, le=500)
    emergency_contact_name: str | None = Field(default=None, max_length=255)
    emergency_contact_phone: str | None = Field(default=None, max_length=20)


class StaffRegisterPatient(BaseModel):
    """Reception registers a walk-in patient. A one-time temporary password is generated and returned once."""
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=255)
    date_of_birth: date | None = None
    gender: Gender | None = None
    blood_group: str | None = Field(default=None, max_length=5)
    emergency_contact_name: str | None = Field(default=None, max_length=255)
    emergency_contact_phone: str | None = Field(default=None, max_length=20)
    ai_consent: bool = False
    consent_method: Literal["verbal", "written"] | None = None
    phone: str | None = Field(default=None, pattern=r"^\+[1-9]\d{7,14}$")
    notify_sms: bool = False
    notify_whatsapp: bool = False
    notify_email: bool = False


class ConsentUpdate(BaseModel):
    ai_consent: bool
    consent_method: Literal["self", "verbal", "written"] = "self"


class PatientResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str
    date_of_birth: date | None
    gender: str | None
    blood_group: str | None
    height_cm: float | None
    weight_kg: float | None
    emergency_contact_name: str | None
    emergency_contact_phone: str | None
    ai_consent: bool
    ai_consent_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class StaffRegisterResponse(BaseModel):
    patient: PatientResponse
    temporary_password: str
    note: str = "Share this temporary password with the patient privately. They must change it at first login."
