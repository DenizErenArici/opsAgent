"""mcp_servers: kiracının bağladığı dış MCP sunucuları (DECISIONS #55)

Token saklanmaz (SECRET_KEY + kiracı + sunucu + token_version'dan türetilir). Uygulama rolü tam CRUD.

Revision ID: d5e6f7a8b9c0
Revises: c4d5e6f7a8b9
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "d5e6f7a8b9c0"
down_revision: Union[str, Sequence[str], None] = "c4d5e6f7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::int"


def upgrade() -> None:
    op.create_table(
        "mcp_servers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False,
                  server_default=sa.text(TENANT)),
        sa.Column("name", sa.String(20), nullable=False),
        sa.Column("url", sa.String(500), nullable=False),
        sa.Column("auth", sa.Enum("token", "none", name="ck_mcpauth", native_enum=False, create_constraint=True,
                                  length=32), nullable=False),
        sa.Column("token_version", sa.Integer(), nullable=False),
        sa.Column("tools", JSONB(), nullable=False),
        sa.Column("enabled_tools", JSONB(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("tenant_id", "name", name="uq_mcp_servers_tenant_name"),
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON mcp_servers TO opsagent_app")
    op.execute("GRANT USAGE ON SEQUENCE mcp_servers_id_seq TO opsagent_app")
    op.execute("ALTER TABLE mcp_servers ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON mcp_servers USING (tenant_id = {TENANT}) "
               f"WITH CHECK (tenant_id = {TENANT})")


def downgrade() -> None:
    op.drop_table("mcp_servers")
