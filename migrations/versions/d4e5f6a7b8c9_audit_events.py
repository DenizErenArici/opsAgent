"""audit_events: kiracı başına salt-eklenir denetim kaydı (Aşama 1c, DECISIONS #43)

Uygulama rolü sadece SELECT + INSERT: kaydı yazan kod onu değiştiremez ya da silemez.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::int"


def upgrade() -> None:
    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False,
                  server_default=sa.text(TENANT)),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actor", sa.String(100), nullable=False),
        sa.Column("actor_user_id", sa.Integer()),  # FK yok: kullanıcı silinse de kayıt kalır
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("target_type", sa.String(32), nullable=False),
        sa.Column("target_id", sa.String(64), nullable=False),
        sa.Column("before", JSONB()),
        sa.Column("after", JSONB()),
    )
    op.create_index("ix_audit_events_target", "audit_events", ["tenant_id", "target_type", "target_id", "at"])
    op.create_index("ix_audit_events_at", "audit_events", ["tenant_id", "at"])
    op.execute("GRANT SELECT, INSERT ON audit_events TO opsagent_app")
    op.execute("GRANT USAGE ON SEQUENCE audit_events_id_seq TO opsagent_app")
    op.execute("ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON audit_events USING (tenant_id = {TENANT}) "
               f"WITH CHECK (tenant_id = {TENANT})")


def downgrade() -> None:
    op.drop_table("audit_events")
