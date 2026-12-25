"""widget_configs + widget_submissions, tickets.channel + access_hash (Aşama 5b)

widget_configs platform tablosu (RLS yok, api_keys deseni): herkese açık istek kiracıyı buradan bulur.
widget_submissions kiracıya ait (RLS).

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "e1f2a3b4c5d6"
down_revision: Union[str, Sequence[str], None] = "d0e1f2a3b4c5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::int"
CATEGORIES = ("BILLING", "PAYMENT", "INTEGRATION", "ACCOUNT", "OTHER")


def upgrade() -> None:
    op.add_column("tickets", sa.Column(
        "channel", sa.Enum("SEED", "PANEL", "WIDGET", name="ck_ticketchannel", native_enum=False,
                           create_constraint=True, length=32), nullable=False, server_default="SEED"))
    op.add_column("tickets", sa.Column("access_hash", sa.String(64)))
    op.create_index("uq_tickets_access_hash", "tickets", ["tenant_id", "access_hash"], unique=True,
                    postgresql_where=sa.text("access_hash IS NOT NULL"))

    op.create_table(
        "widget_configs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False,
                  unique=True),
        sa.Column("public_key", sa.String(40), nullable=False, unique=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("allowed_origins", JSONB(), nullable=False),
        sa.Column("placement", sa.String(10), nullable=False),
        sa.Column("color", sa.String(7), nullable=False),
        sa.Column("language", sa.String(2), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "widget_submissions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False,
                  server_default=sa.text(TENANT)),
        sa.Column("email", sa.String(200), nullable=False),
        sa.Column("contact_name", sa.String(100), nullable=False),
        sa.Column("company_name", sa.String(200), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("category", sa.Enum(*CATEGORIES, name="ck_ticketcategory", native_enum=False,
                                      create_constraint=True, length=32), nullable=False),
        sa.Column("token_hash", sa.String(64)),
        sa.Column("status", sa.Enum("UNVERIFIED", "ACCEPTED", "MERGED", "EXPIRED", name="ck_submissionstatus",
                                    native_enum=False, create_constraint=True, length=32), nullable=False),
        sa.Column("ticket_id", sa.Integer(), sa.ForeignKey("tickets.id", ondelete="SET NULL")),
        sa.Column("ip_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_widget_submissions_token", "widget_submissions", ["tenant_id", "token_hash"])
    op.execute("GRANT SELECT, INSERT, UPDATE ON widget_configs TO opsagent_app")
    op.execute("GRANT USAGE ON SEQUENCE widget_configs_id_seq TO opsagent_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON widget_submissions TO opsagent_app")
    op.execute("ALTER TABLE widget_submissions ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON widget_submissions USING (tenant_id = {TENANT}) "
               f"WITH CHECK (tenant_id = {TENANT})")


def downgrade() -> None:
    op.drop_table("widget_submissions")
    op.drop_table("widget_configs")
    op.drop_index("uq_tickets_access_hash", table_name="tickets")
    op.drop_column("tickets", "access_hash")
    op.drop_column("tickets", "channel")
