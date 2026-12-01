"""Organisations (each lab/hospital is isolated from the others) and the tables that hang off them."""
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.db.base_class import Base


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(60), unique=True, index=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # letterhead used on printed reports
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    accreditation: Mapped[str | None] = mapped_column(String(200), nullable=True)   # e.g. "NABL MC-1234" — free text, never verified by us
    report_footer: Mapped[str | None] = mapped_column(Text, nullable=True)
    signature_path: Mapped[str | None] = mapped_column(String(300), nullable=True)  # encrypted PNG
    signatory_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    signatory_title: Mapped[str | None] = mapped_column(String(160), nullable=True)
    accession_prefix: Mapped[str] = mapped_column(String(8), default="LAB", server_default="LAB")
    # billing
    tax_pct: Mapped[float] = mapped_column(Numeric(5, 2), default=0, server_default="0")
    tax_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    tax_registration: Mapped[str | None] = mapped_column(String(40), nullable=True)   # printed as typed, e.g. GSTIN; never checked by us
    invoice_footer: Mapped[str | None] = mapped_column(Text, nullable=True)
    # privacy (DPDP): who patients can complain to, and how long clinical records must be kept
    grievance_officer_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    grievance_officer_email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    retention_years: Mapped[int] = mapped_column(Integer, default=5, server_default="5")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AuthToken(Base):
    """One-time tokens for password reset and e-mail verification. Only a SHA-256 hash is stored."""
    __tablename__ = "auth_tokens"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), index=True, nullable=False)
    purpose: Mapped[str] = mapped_column(String(12), nullable=False)          # reset | verify
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class LabOrderRevision(Base):
    """Snapshot of a released report taken before it is amended, so every version stays on record."""
    __tablename__ = "lab_order_revisions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("lab_orders.id"), index=True, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AnalyteOverride(Base):
    """A lab's own reference ranges for a built-in test (kind='override') or a test the lab added (kind='custom')."""
    __tablename__ = "analyte_overrides"
    __table_args__ = (UniqueConstraint("organization_id", "code", name="uq_analyte_org_code"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), index=True, nullable=False)
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)


class AnalyteHistory(Base):
    __tablename__ = "analyte_history"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), index=True, nullable=False)
    code: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    old: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    new: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    changed_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Notification(Base):
    """Outbox: every e-mail / SMS / WhatsApp we try to send, with its outcome. Messages never contain results."""
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), index=True, nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    channel: Mapped[str] = mapped_column(String(10), nullable=False)         # email | sms | whatsapp
    to_addr: Mapped[str] = mapped_column(String(160), nullable=False)
    template: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(10), default="queued")        # queued | sent | failed | skipped
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(nullable=True)


class AccessionCounter(Base):
    __tablename__ = "accession_counters"

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, default=0)
