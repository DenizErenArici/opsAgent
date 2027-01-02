"""İş kuyruğu (Aşama 7, DECISIONS #85): hangi işi kim üstlendi. İşin kendisi burada değil, kendi tablosunda.

Revision ID: ff4a5b6c7d8e
Revises: fe3f4a5b6c7d
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "ff4a5b6c7d8e"
down_revision: Union[str, Sequence[str], None] = "fe3f4a5b6c7d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::int"


def upgrade() -> None:
    op.create_table(
        "work_claims",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False,
                  server_default=sa.text(TENANT)),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("ref", sa.String(40), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("display", sa.String(200), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("tenant_id", "kind", "ref", name="uq_work_claims_item"),
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON work_claims TO opsagent_app")
    op.execute("GRANT USAGE ON SEQUENCE work_claims_id_seq TO opsagent_app")
    op.execute("ALTER TABLE work_claims ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON work_claims USING (tenant_id = {TENANT}) "
               f"WITH CHECK (tenant_id = {TENANT})")


def downgrade() -> None:
    op.drop_table("work_claims")
