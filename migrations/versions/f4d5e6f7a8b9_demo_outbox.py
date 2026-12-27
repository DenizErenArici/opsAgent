"""demo_outbox: demo kiracısının e-postaları ve webhook çağrıları (gönderilmez, panelde gösterilir)

Revision ID: f4d5e6f7a8b9
Revises: f3c4d5e6f7a8
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f4d5e6f7a8b9"
down_revision: Union[str, Sequence[str], None] = "f3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::int"


def upgrade() -> None:
    op.create_table(
        "demo_outbox",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False,
                  server_default=sa.text(TENANT)),
        sa.Column("kind", sa.Enum("MAIL", "WEBHOOK", name="ck_outboxkind", native_enum=False, create_constraint=True,
                                  length=32), nullable=False),
        sa.Column("recipient", sa.String(500), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_demo_outbox_tenant_created", "demo_outbox", ["tenant_id", sa.text("created_at DESC")])
    op.execute("GRANT SELECT, INSERT ON demo_outbox TO opsagent_app")
    op.execute("GRANT USAGE ON SEQUENCE demo_outbox_id_seq TO opsagent_app")
    op.execute("ALTER TABLE demo_outbox ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON demo_outbox USING (tenant_id = {TENANT}) "
               f"WITH CHECK (tenant_id = {TENANT})")


def downgrade() -> None:
    op.drop_table("demo_outbox")
