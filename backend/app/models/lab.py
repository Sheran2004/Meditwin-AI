"""Blood-test workflow: an order (what was requested) and its per-analyte results."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.db.base_class import Base
from app.models.billing import Invoice  # noqa: F401  (registers the table the invoice_id foreign key points at)


class LabOrder(Base):
    __tablename__ = "lab_orders"
    __table_args__ = (UniqueConstraint("organization_id", "accession_no", name="uq_lab_org_accession"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), index=True, nullable=False)
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id"), index=True, nullable=False)
    ordered_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    panels: Mapped[list] = mapped_column(JSONB, nullable=False)                 # e.g. ["CBC", "LIPID"]
    priority: Mapped[str] = mapped_column(String(10), default="routine")        # routine | urgent
    status: Mapped[str] = mapped_column(String(15), default="ordered", index=True)  # ordered|collected|in_review|released
    has_critical: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    ai_draft: Mapped[dict | None] = mapped_column(JSONB, nullable=True)         # AI-written explanation (unapproved)
    explanation: Mapped[dict | None] = mapped_column(JSONB, nullable=True)      # human-approved explanation shown to patient
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    collected_at: Mapped[datetime | None] = mapped_column(nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(nullable=True)
    released_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("invoices.id"), nullable=True, index=True)
    referring_doctor: Mapped[str | None] = mapped_column(String(120), nullable=True)   # free text: the person who asked for the test
    # --- sample tracking and patient identity ---
    accession_no: Mapped[str] = mapped_column(String(32), nullable=False)            # the number printed as the barcode on the sample label
    collected_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    identity_check: Mapped[dict | None] = mapped_column(JSONB, nullable=True)         # who confirmed which identifiers at collection
    sample_verified_at: Mapped[datetime | None] = mapped_column(nullable=True)         # accession scanned before results were entered
    sample_verified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    # --- amendments ---
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    amended_at: Mapped[datetime | None] = mapped_column(nullable=True)
    amend_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class LabResult(Base):
    __tablename__ = "lab_results"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("lab_orders.id"), index=True, nullable=False)
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id"), index=True, nullable=False)
    code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    value: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(30), nullable=False)
    reported_value: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    reported_unit: Mapped[str] = mapped_column(String(30), nullable=False)
    low: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    high: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    ref_text: Mapped[str] = mapped_column(String(60), default="")
    flag: Mapped[str] = mapped_column(String(20), default="normal")
    severity: Mapped[int] = mapped_column(Integer, default=0)
    interpretation: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[list] = mapped_column(JSONB, default=list)
    delta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    source: Mapped[str] = mapped_column(String(10), default="manual")          # manual | ocr_ai
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
