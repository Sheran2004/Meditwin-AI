"""One imaging order (X-ray / CT / MRI / ultrasound) and everything the technician records on it."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.db.base_class import Base
from app.models.billing import Invoice  # noqa: F401  (registers the table the invoice_id foreign key points at)


class ImagingStudy(Base):
    __tablename__ = "imaging_studies"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), index=True, nullable=False)
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id"), index=True, nullable=False)
    ordered_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    modality: Mapped[str] = mapped_column(String(12), nullable=False)             # xray | ct | mri | ultrasound
    body_part: Mapped[str] = mapped_column(String(12), nullable=False)
    priority: Mapped[str] = mapped_column(String(10), default="routine")          # routine | urgent
    indication: Mapped[str | None] = mapped_column(Text, nullable=True)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("invoices.id"), nullable=True, index=True)
    referring_doctor: Mapped[str | None] = mapped_column(String(120), nullable=True)   # free text: the person who asked for the test
    status: Mapped[str] = mapped_column(String(12), default="ordered", index=True)  # ordered|screened|imaged|released
    screening: Mapped[dict | None] = mapped_column(JSONB, nullable=True)         # {answers, status, findings, egfr_used}
    screening_status: Mapped[str | None] = mapped_column(String(12), nullable=True)  # clear|needs_review|blocked
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    override_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    image_path: Mapped[str | None] = mapped_column(String(300), nullable=True)   # encrypted file on disk
    image_kind: Mapped[str | None] = mapped_column(String(10), nullable=True)    # png | jpeg | dicom
    image_meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)        # technical DICOM tags only (no PHI)
    qc: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    ai: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    ai_flagged: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    est_dose_msv: Mapped[float] = mapped_column(Numeric(6, 3), default=0)
    tech_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    patient_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    performed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    imaged_at: Mapped[datetime | None] = mapped_column(nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(nullable=True)
    released_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
