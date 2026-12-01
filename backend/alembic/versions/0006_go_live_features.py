"""go-live features: referring doctor, billing, analyser interface, erasure requests, org billing/privacy settings, indexes

Revision ID: 0006
Revises: 0005
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None
UUID = postgresql.UUID(as_uuid=True)
now = sa.func.now()


def _pk():
    return sa.Column("id", UUID, primary_key=True)


def upgrade() -> None:
    # organisation settings
    op.add_column("organizations", sa.Column("tax_pct", sa.Numeric(5, 2), nullable=False, server_default="0"))
    for c, n in (("tax_label", 40), ("tax_registration", 40), ("grievance_officer_name", 120), ("grievance_officer_email", 160)):
        op.add_column("organizations", sa.Column(c, sa.String(n)))
    op.add_column("organizations", sa.Column("invoice_footer", sa.Text()))
    op.add_column("organizations", sa.Column("retention_years", sa.Integer(), nullable=False, server_default="5"))

    op.create_table("invoices", _pk(),
        sa.Column("organization_id", UUID, sa.ForeignKey("organizations.id"), nullable=False), sa.Column("patient_id", UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("invoice_no", sa.String(32), nullable=False), sa.Column("status", sa.String(8), nullable=False, server_default="issued"),
        sa.Column("lines", postgresql.JSONB(), nullable=False), sa.Column("subtotal", sa.Numeric(12, 2), nullable=False),
        sa.Column("discount", sa.Numeric(12, 2), nullable=False, server_default="0"), sa.Column("discount_reason", sa.Text()),
        sa.Column("tax_pct", sa.Numeric(5, 2), nullable=False, server_default="0"), sa.Column("tax_label", sa.String(40)),
        sa.Column("tax_amount", sa.Numeric(12, 2), nullable=False, server_default="0"), sa.Column("total", sa.Numeric(12, 2), nullable=False),
        sa.Column("notes", sa.Text()), sa.Column("issued_at", sa.DateTime(), server_default=now), sa.Column("issued_by", UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("void_reason", sa.Text()), sa.Column("voided_at", sa.DateTime()), sa.Column("voided_by", UUID, sa.ForeignKey("users.id")),
        sa.UniqueConstraint("organization_id", "invoice_no", name="uq_invoice_org_no"))
    op.create_index("ix_invoices_organization_id", "invoices", ["organization_id"])
    op.create_index("ix_invoices_patient_id", "invoices", ["patient_id"])
    op.create_table("payments", _pk(),
        sa.Column("organization_id", UUID, sa.ForeignKey("organizations.id"), nullable=False), sa.Column("invoice_id", UUID, sa.ForeignKey("invoices.id"), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False, server_default="payment"), sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("method", sa.String(12), nullable=False), sa.Column("reference", sa.String(60)), sa.Column("idem_key", sa.String(64)), sa.Column("reason", sa.Text()),
        sa.Column("received_by", UUID, sa.ForeignKey("users.id"), nullable=False), sa.Column("received_at", sa.DateTime(), server_default=now),
        sa.CheckConstraint("amount > 0", name="ck_payment_positive"), sa.UniqueConstraint("invoice_id", "idem_key", name="uq_payment_idem"))
    op.create_index("ix_payments_organization_id", "payments", ["organization_id"])
    op.create_index("ix_payments_invoice_id", "payments", ["invoice_id"])
    op.create_table("invoice_counters", sa.Column("organization_id", UUID, sa.ForeignKey("organizations.id"), primary_key=True),
        sa.Column("fy", sa.String(4), primary_key=True), sa.Column("seq", sa.Integer(), nullable=False, server_default="0"))
    op.create_table("service_prices", _pk(),
        sa.Column("organization_id", UUID, sa.ForeignKey("organizations.id"), nullable=False), sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("code", sa.String(40), nullable=False), sa.Column("price", sa.Numeric(12, 2), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=now), sa.Column("updated_by", UUID, sa.ForeignKey("users.id")),
        sa.UniqueConstraint("organization_id", "kind", "code", name="uq_price_org_kind_code"), sa.CheckConstraint("price >= 0", name="ck_price_nonneg"))
    op.create_index("ix_service_prices_organization_id", "service_prices", ["organization_id"])

    # orders and studies: who asked for them, and which invoice covers them
    for t in ("lab_orders", "imaging_studies"):
        op.add_column(t, sa.Column("invoice_id", UUID, sa.ForeignKey("invoices.id")))
        op.add_column(t, sa.Column("referring_doctor", sa.String(120)))
        op.create_index(f"ix_{t}_invoice_id", t, ["invoice_id"])

    op.create_table("instruments", _pk(),
        sa.Column("organization_id", UUID, sa.ForeignKey("organizations.id"), nullable=False), sa.Column("name", sa.String(80), nullable=False),
        sa.Column("vendor_model", sa.String(120)), sa.Column("protocol", sa.String(6), nullable=False),
        sa.Column("api_key_hash", sa.String(64), nullable=False, unique=True), sa.Column("key_prefix", sa.String(10), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()), sa.Column("last_seen_at", sa.DateTime()),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")), sa.Column("created_at", sa.DateTime(), server_default=now))
    op.create_index("ix_instruments_organization_id", "instruments", ["organization_id"])
    op.create_table("instrument_codes", _pk(),
        sa.Column("instrument_id", UUID, sa.ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("instrument_code", sa.String(40), nullable=False), sa.Column("analyte_code", sa.String(20), nullable=False), sa.Column("unit", sa.String(30)),
        sa.UniqueConstraint("instrument_id", "instrument_code", name="uq_instrument_code"))
    op.create_index("ix_instrument_codes_instrument_id", "instrument_codes", ["instrument_id"])
    op.create_table("instrument_messages", _pk(),
        sa.Column("organization_id", UUID, sa.ForeignKey("organizations.id"), nullable=False), sa.Column("instrument_id", UUID, sa.ForeignKey("instruments.id"), nullable=False),
        sa.Column("protocol", sa.String(6), nullable=False), sa.Column("raw", sa.Text(), nullable=False), sa.Column("raw_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(10), nullable=False), sa.Column("accession_no", sa.String(40)), sa.Column("order_id", UUID, sa.ForeignKey("lab_orders.id")),
        sa.Column("detail", postgresql.JSONB()), sa.Column("error", sa.Text()), sa.Column("received_at", sa.DateTime(), server_default=now),
        sa.UniqueConstraint("instrument_id", "raw_hash", name="uq_instrument_message"))
    op.create_index("ix_instrument_messages_organization_id", "instrument_messages", ["organization_id"])
    op.create_index("ix_instrument_messages_instrument_id", "instrument_messages", ["instrument_id"])

    op.create_table("erasure_requests", _pk(),
        sa.Column("organization_id", UUID, sa.ForeignKey("organizations.id"), nullable=False), sa.Column("patient_id", UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("requested_by", UUID, sa.ForeignKey("users.id"), nullable=False), sa.Column("reason", sa.Text()),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending"), sa.Column("decision_note", sa.Text()),
        sa.Column("decided_by", UUID, sa.ForeignKey("users.id")), sa.Column("decided_at", sa.DateTime()), sa.Column("created_at", sa.DateTime(), server_default=now))
    op.create_index("ix_erasure_requests_organization_id", "erasure_requests", ["organization_id"])
    op.create_index("ix_erasure_requests_patient_id", "erasure_requests", ["patient_id"])

    # indexes for the lists and the audit view once there is real volume
    op.create_index("ix_audit_logs_org_time", "audit_logs", ["organization_id", "timestamp"])
    op.create_index("ix_audit_logs_user_id", "audit_logs", ["user_id"])
    op.create_index("ix_notifications_created_at", "notifications", ["created_at"])
    op.create_index("ix_lab_orders_org_status", "lab_orders", ["organization_id", "status"])
    op.create_index("ix_imaging_studies_org_status", "imaging_studies", ["organization_id", "status"])
    op.create_index("ix_vitals_patient_time", "vitals", ["patient_id", "recorded_at"])


def downgrade() -> None:
    for i, t in (("ix_vitals_patient_time", "vitals"), ("ix_imaging_studies_org_status", "imaging_studies"), ("ix_lab_orders_org_status", "lab_orders"),
                 ("ix_notifications_created_at", "notifications"), ("ix_audit_logs_user_id", "audit_logs"), ("ix_audit_logs_org_time", "audit_logs")):
        op.drop_index(i, table_name=t)
    for t in ("erasure_requests", "instrument_messages", "instrument_codes", "instruments", "service_prices", "invoice_counters", "payments"):
        op.drop_table(t)
    for t in ("lab_orders", "imaging_studies"):
        op.drop_index(f"ix_{t}_invoice_id", table_name=t)
        op.drop_column(t, "referring_doctor")
        op.drop_column(t, "invoice_id")
    op.drop_table("invoices")
    for c in ("retention_years", "invoice_footer", "grievance_officer_email", "grievance_officer_name", "tax_registration", "tax_label", "tax_pct"):
        op.drop_column("organizations", c)
