"""Laboratory analysers connected through the bridge: each has its own API key, a code map, and an inbox of messages it sent."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.db.base_class import Base


class Instrument(Base):
    __tablename__ = "instruments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    vendor_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    protocol: Mapped[str] = mapped_column(String(6), nullable=False)          # hl7 | astm
    api_key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)   # only a hash of the key is stored
    key_prefix: Mapped[str] = mapped_column(String(10), nullable=False)       # first characters, to recognise a key
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    last_seen_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class InstrumentCode(Base):
    """Maps the analyser's own test code (for example 'WBC' or '718-7') to one of the lab's tests."""
    __tablename__ = "instrument_codes"
    __table_args__ = (UniqueConstraint("instrument_id", "instrument_code", name="uq_instrument_code"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    instrument_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("instruments.id", ondelete="CASCADE"), index=True, nullable=False)
    instrument_code: Mapped[str] = mapped_column(String(40), nullable=False)
    analyte_code: Mapped[str] = mapped_column(String(20), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(30), nullable=True)       # use when the analyser sends no unit


class InstrumentMessage(Base):
    __tablename__ = "instrument_messages"
    __table_args__ = (UniqueConstraint("instrument_id", "raw_hash", name="uq_instrument_message"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), index=True, nullable=False)
    instrument_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("instruments.id"), index=True, nullable=False)
    protocol: Mapped[str] = mapped_column(String(6), nullable=False)
    raw: Mapped[str] = mapped_column(Text, nullable=False)
    raw_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)          # applied | held | unmatched | error | dismissed
    accession_no: Mapped[str | None] = mapped_column(String(40), nullable=True)
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("lab_orders.id"), nullable=True)
    detail: Mapped[dict | None] = mapped_column(JSONB, nullable=True)         # parsed results, mapped / unmapped codes
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())
