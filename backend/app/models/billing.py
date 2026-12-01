"""Billing: a lab's price list, invoices with numbered lines, and payments/refunds. Amounts are exact decimals in rupees."""
import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.db.base_class import Base


class ServicePrice(Base):
    __tablename__ = "service_prices"
    __table_args__ = (UniqueConstraint("organization_id", "kind", "code", name="uq_price_org_kind_code"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)            # test | panel | imaging
    code: Mapped[str] = mapped_column(String(40), nullable=False)            # HGB | CBC | xray:chest
    price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (UniqueConstraint("organization_id", "invoice_no", name="uq_invoice_org_no"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), index=True, nullable=False)
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id"), index=True, nullable=False)
    invoice_no: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(8), default="issued")          # issued | void
    lines: Mapped[list] = mapped_column(JSONB, nullable=False)
    subtotal: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    discount: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    discount_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    tax_pct: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    tax_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    tax_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    total: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    issued_at: Mapped[datetime] = mapped_column(server_default=func.now())
    issued_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    void_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    voided_at: Mapped[datetime | None] = mapped_column(nullable=True)
    voided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("invoice_id", "idem_key", name="uq_payment_idem"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), index=True, nullable=False)
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("invoices.id"), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(8), default="payment")           # payment | refund
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)     # always positive; kind says the direction
    method: Mapped[str] = mapped_column(String(12), nullable=False)           # cash | upi | card | bank | other
    reference: Mapped[str | None] = mapped_column(String(60), nullable=True)
    idem_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())


class InvoiceCounter(Base):
    __tablename__ = "invoice_counters"

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), primary_key=True)
    fy: Mapped[str] = mapped_column(String(4), primary_key=True)              # financial year, e.g. "2627" for Apr 2026 to Mar 2027
    seq: Mapped[int] = mapped_column(Integer, default=0)
