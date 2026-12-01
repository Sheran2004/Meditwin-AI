"""MVP foundations: organisations (multi-lab), sample tracking, amendments, editable ranges, MFA, verification, notifications

Revision ID: 0005
Revises: 0004
"""
import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)


def _uuid_pk():
    return sa.Column("id", UUID, primary_key=True)


def upgrade() -> None:
    op.create_table(
        "organizations", _uuid_pk(),
        sa.Column("name", sa.String(160), nullable=False), sa.Column("slug", sa.String(60), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("address", sa.Text()), sa.Column("phone", sa.String(40)), sa.Column("email", sa.String(160)),
        sa.Column("accreditation", sa.String(200)), sa.Column("report_footer", sa.Text()), sa.Column("signature_path", sa.String(300)),
        sa.Column("signatory_name", sa.String(160)), sa.Column("signatory_title", sa.String(160)),
        sa.Column("accession_prefix", sa.String(8), nullable=False, server_default="LAB"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_organizations_slug", "organizations", ["slug"], unique=True)

    # Every existing row belongs to one default organisation, so a v2 database upgrades without losing anything.
    default_id = str(uuid.uuid4())
    op.execute(sa.text("INSERT INTO organizations (id, name, slug) VALUES (CAST(:i AS uuid), 'Default Lab', 'default')").bindparams(i=default_id))

    def add_org(table: str, nullable: bool):
        op.add_column(table, sa.Column("organization_id", UUID, sa.ForeignKey("organizations.id"), nullable=True))
        op.execute(sa.text(f"UPDATE {table} SET organization_id = CAST(:i AS uuid)").bindparams(i=default_id))
        if not nullable:
            op.alter_column(table, "organization_id", nullable=False)
        op.create_index(f"ix_{table}_organization_id", table, ["organization_id"])

    for t in ("users", "patients", "lab_orders", "imaging_studies"):
        add_org(t, nullable=False)
    add_org("audit_logs", nullable=True)

    # users: platform admin, e-mail verification, MFA, notification preferences
    op.add_column("users", sa.Column("is_platform_admin", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime()))
    op.add_column("users", sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("users", sa.Column("mfa_secret_enc", sa.String(400)))
    op.add_column("users", sa.Column("mfa_recovery", postgresql.JSONB()))
    op.add_column("users", sa.Column("mfa_last_step", sa.Integer()))
    op.add_column("users", sa.Column("phone", sa.String(20)))
    for c in ("notify_email", "notify_sms", "notify_whatsapp"):
        op.add_column("users", sa.Column(c, sa.Boolean(), nullable=False, server_default=sa.false()))
    # accounts that already exist were created by an admin or registered earlier: treat their e-mail as accepted
    op.execute("UPDATE users SET email_verified_at = now() WHERE email_verified_at IS NULL")

    # lab orders: accession number, identity check, sample verification, versions
    op.add_column("lab_orders", sa.Column("accession_no", sa.String(32)))
    op.execute("UPDATE lab_orders SET accession_no = 'LEGACY-' || upper(substr(replace(id::text, '-', ''), 1, 10))")
    op.alter_column("lab_orders", "accession_no", nullable=False)
    op.create_unique_constraint("uq_lab_org_accession", "lab_orders", ["organization_id", "accession_no"])
    op.add_column("lab_orders", sa.Column("collected_by", UUID, sa.ForeignKey("users.id")))
    op.add_column("lab_orders", sa.Column("identity_check", postgresql.JSONB()))
    op.add_column("lab_orders", sa.Column("sample_verified_at", sa.DateTime()))
    op.add_column("lab_orders", sa.Column("sample_verified_by", UUID, sa.ForeignKey("users.id")))
    op.add_column("lab_orders", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("lab_orders", sa.Column("amended_at", sa.DateTime()))
    op.add_column("lab_orders", sa.Column("amend_reason", sa.Text()))
    # results entered before this migration need no scan: mark them verified so nothing in flight gets stuck
    op.execute("UPDATE lab_orders SET sample_verified_at = now() WHERE status <> 'ordered'")

    op.create_table(
        "auth_tokens", _uuid_pk(),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id"), nullable=False), sa.Column("purpose", sa.String(12), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False), sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime()), sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_auth_tokens_user_id", "auth_tokens", ["user_id"])
    op.create_index("ix_auth_tokens_token_hash", "auth_tokens", ["token_hash"], unique=True)

    op.create_table(
        "lab_order_revisions", _uuid_pk(),
        sa.Column("order_id", UUID, sa.ForeignKey("lab_orders.id"), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False), sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=False), sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_lab_order_revisions_order_id", "lab_order_revisions", ["order_id"])

    op.create_table(
        "analyte_overrides", _uuid_pk(),
        sa.Column("organization_id", UUID, sa.ForeignKey("organizations.id"), nullable=False), sa.Column("code", sa.String(20), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False), sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime()), sa.Column("confirmed_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()), sa.Column("updated_by", UUID, sa.ForeignKey("users.id")),
        sa.UniqueConstraint("organization_id", "code", name="uq_analyte_org_code"),
    )
    op.create_index("ix_analyte_overrides_organization_id", "analyte_overrides", ["organization_id"])

    op.create_table(
        "analyte_history", _uuid_pk(),
        sa.Column("organization_id", UUID, sa.ForeignKey("organizations.id"), nullable=False), sa.Column("code", sa.String(20), nullable=False),
        sa.Column("old", postgresql.JSONB()), sa.Column("new", postgresql.JSONB()), sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("changed_by", UUID, sa.ForeignKey("users.id"), nullable=False), sa.Column("changed_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_analyte_history_organization_id", "analyte_history", ["organization_id"])
    op.create_index("ix_analyte_history_code", "analyte_history", ["code"])

    op.create_table(
        "notifications", _uuid_pk(),
        sa.Column("organization_id", UUID, sa.ForeignKey("organizations.id")), sa.Column("user_id", UUID, sa.ForeignKey("users.id")),
        sa.Column("channel", sa.String(10), nullable=False), sa.Column("to_addr", sa.String(160), nullable=False),
        sa.Column("template", sa.String(40), nullable=False), sa.Column("status", sa.String(10), nullable=False, server_default="queued"),
        sa.Column("error", sa.Text()), sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()), sa.Column("sent_at", sa.DateTime()),
    )
    op.create_index("ix_notifications_organization_id", "notifications", ["organization_id"])

    op.create_table(
        "accession_counters",
        sa.Column("organization_id", UUID, sa.ForeignKey("organizations.id"), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True), sa.Column("seq", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    for t in ("accession_counters", "notifications", "analyte_history", "analyte_overrides", "lab_order_revisions", "auth_tokens"):
        op.drop_table(t)
    for c in ("amend_reason", "amended_at", "version", "sample_verified_by", "sample_verified_at", "identity_check", "collected_by"):
        op.drop_column("lab_orders", c)
    op.drop_constraint("uq_lab_org_accession", "lab_orders", type_="unique")
    op.drop_column("lab_orders", "accession_no")
    for c in ("notify_whatsapp", "notify_sms", "notify_email", "phone", "mfa_last_step", "mfa_recovery", "mfa_secret_enc", "mfa_enabled", "email_verified_at", "is_platform_admin"):
        op.drop_column("users", c)
    for t in ("audit_logs", "imaging_studies", "lab_orders", "patients", "users"):
        op.drop_index(f"ix_{t}_organization_id", table_name=t)
        op.drop_column(t, "organization_id")
    op.drop_table("organizations")
