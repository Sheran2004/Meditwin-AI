"""Schemas for billing. Amounts are exact decimals with at most two decimal places."""
import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import CleanLine

METHODS = Literal["cash", "upi", "card", "bank", "other"]


class ExtraLine(BaseModel):
    description: CleanLine = Field(min_length=1)
    amount: Decimal = Field(ge=0, le=1_000_000, decimal_places=2)


class InvoiceCreate(BaseModel):
    patient_id: uuid.UUID
    lab_order_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    study_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    extra_lines: list[ExtraLine] = Field(default_factory=list, max_length=10)
    discount: Decimal = Field(default=Decimal("0"), ge=0, le=1_000_000, decimal_places=2)
    discount_reason: CleanLine | None = None
    notes: str | None = Field(default=None, max_length=300)
    confirm_unpriced: bool = False


class PaymentCreate(BaseModel):
    amount: Decimal = Field(gt=0, le=1_000_000, decimal_places=2)
    method: METHODS
    reference: CleanLine | None = None
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class RefundCreate(BaseModel):
    amount: Decimal = Field(gt=0, le=1_000_000, decimal_places=2)
    method: METHODS
    reason: str = Field(min_length=5, max_length=300)


class VoidRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=300)


class PriceItem(BaseModel):
    kind: Literal["test", "panel", "imaging"]
    code: str = Field(min_length=1, max_length=40)
    price: Decimal | None = Field(default=None, ge=0, le=1_000_000, decimal_places=2)


class PriceUpdate(BaseModel):
    items: list[PriceItem] = Field(min_length=1, max_length=500)
