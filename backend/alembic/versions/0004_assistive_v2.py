"""v2: lab/imaging staff roles, account-security columns, refresh tokens, lab + imaging workflow, NEWS2, AI consent

Revision ID: 0004
Revises: 0003
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Make sure EVERY role exists as a lowercase label. (Some databases were created with the member NAMES in upper
    # case — SQLAlchemy's default — others with lowercase values. After this migration both converge on lowercase.)
    # New enum labels must be committed before they can be used -> run outside the transaction.
    with op.get_context().autocommit_block():
        for label in ("admin", "doctor", "patient", "nurse", "reception", "lab_tech", "radiology_tech"):
            op.execute(f"ALTER TYPE user_role ADD VALUE IF NOT EXISTS '{label}'")
    op.execute("UPDATE users SET role = lower(role::text)::user_role WHERE role::text <> lower(role::text)")

    # users: account security
    op.add_column("users", sa.Column("failed_login_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("locked_until", sa.DateTime(), nullable=True))
    op.add_column("users", sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()))

    # patients: consent for AI processing
    op.add_column("patients", sa.Column("ai_consent", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("patients", sa.Column("ai_consent_at", sa.DateTime(), nullable=True))
    op.add_column("patients", sa.Column("consent_method", sa.String(20), nullable=True))

    # vitals: NEWS2 inputs/outputs
    op.add_column("vitals", sa.Column("on_oxygen", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("vitals", sa.Column("consciousness", sa.String(15), nullable=False, server_default="alert"))
    op.add_column("vitals", sa.Column("news2_score", sa.Integer(), nullable=True))
    op.add_column("vitals", sa.Column("news2_band", sa.String(12), nullable=True))
    op.add_column("vitals", sa.Column("recorded_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True))

    op.create_table(
        "refresh_tokens",
        sa.Column("jti", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])

    op.create_table(
        "lab_orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("ordered_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("panels", postgresql.JSONB(), nullable=False),
        sa.Column("priority", sa.String(10), nullable=False, server_default="routine"),
        sa.Column("status", sa.String(15), nullable=False, server_default="ordered"),
        sa.Column("has_critical", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ai_draft", postgresql.JSONB(), nullable=True),
        sa.Column("explanation", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("collected_at", sa.DateTime(), nullable=True),
        sa.Column("released_at", sa.DateTime(), nullable=True),
        sa.Column("released_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_lab_orders_patient_id", "lab_orders", ["patient_id"])
    op.create_index("ix_lab_orders_status", "lab_orders", ["status"])

    op.create_table(
        "lab_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("lab_orders.id"), nullable=False),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("value", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit", sa.String(30), nullable=False),
        sa.Column("reported_value", sa.Numeric(14, 3), nullable=False),
        sa.Column("reported_unit", sa.String(30), nullable=False),
        sa.Column("low", sa.Numeric(14, 3), nullable=True),
        sa.Column("high", sa.Numeric(14, 3), nullable=True),
        sa.Column("ref_text", sa.String(60), nullable=False, server_default=""),
        sa.Column("flag", sa.String(20), nullable=False, server_default="normal"),
        sa.Column("severity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("interpretation", sa.Text(), nullable=True),
        sa.Column("notes", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("delta", postgresql.JSONB(), nullable=True),
        sa.Column("source", sa.String(10), nullable=False, server_default="manual"),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("verified_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_lab_results_order_id", "lab_results", ["order_id"])
    op.create_index("ix_lab_results_patient_id", "lab_results", ["patient_id"])
    op.create_index("ix_lab_results_code", "lab_results", ["code"])

    op.create_table(
        "imaging_studies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("ordered_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("modality", sa.String(12), nullable=False),
        sa.Column("body_part", sa.String(12), nullable=False),
        sa.Column("priority", sa.String(10), nullable=False, server_default="routine"),
        sa.Column("indication", sa.Text(), nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="ordered"),
        sa.Column("screening", postgresql.JSONB(), nullable=True),
        sa.Column("screening_status", sa.String(12), nullable=True),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("override_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("image_path", sa.String(300), nullable=True),
        sa.Column("image_kind", sa.String(10), nullable=True),
        sa.Column("image_meta", postgresql.JSONB(), nullable=True),
        sa.Column("qc", postgresql.JSONB(), nullable=True),
        sa.Column("ai", postgresql.JSONB(), nullable=True),
        sa.Column("ai_flagged", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("est_dose_msv", sa.Numeric(6, 3), nullable=False, server_default="0"),
        sa.Column("tech_notes", sa.Text(), nullable=True),
        sa.Column("patient_summary", sa.Text(), nullable=True),
        sa.Column("performed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("imaged_at", sa.DateTime(), nullable=True),
        sa.Column("released_at", sa.DateTime(), nullable=True),
        sa.Column("released_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_imaging_studies_patient_id", "imaging_studies", ["patient_id"])
    op.create_index("ix_imaging_studies_status", "imaging_studies", ["status"])


def downgrade() -> None:
    op.drop_table("imaging_studies")
    op.drop_table("lab_results")
    op.drop_table("lab_orders")
    op.drop_table("refresh_tokens")
    for c in ("recorded_by", "news2_band", "news2_score", "consciousness", "on_oxygen"):
        op.drop_column("vitals", c)
    for c in ("consent_method", "ai_consent_at", "ai_consent"):
        op.drop_column("patients", c)
    for c in ("must_change_password", "locked_until", "failed_login_count"):
        op.drop_column("users", c)
