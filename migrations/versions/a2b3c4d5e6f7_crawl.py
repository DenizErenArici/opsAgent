"""crawl_sources + articles.source / source_url (Aşama 5c)

Taranan makale elle yazılandan source sütunuyla ayrılır; source_url kiracı içinde tek (kısmi unique).
crawl_sources kiracıya ait (RLS), kiracı başına tek satır.

Revision ID: a2b3c4d5e6f7
Revises: e1f2a3b4c5d6
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a2b3c4d5e6f7"
down_revision: Union[str, Sequence[str], None] = "e1f2a3b4c5d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::int"


def upgrade() -> None:
    op.add_column("articles", sa.Column(
        "source", sa.Enum("MANUAL", "CRAWL", name="ck_articlesource", native_enum=False, create_constraint=True,
                          length=32), nullable=False, server_default="MANUAL"))
    op.add_column("articles", sa.Column("source_url", sa.String(1000)))
    op.create_index("uq_articles_source_url", "articles", ["tenant_id", "source_url"], unique=True,
                    postgresql_where=sa.text("source_url IS NOT NULL"))

    op.create_table(
        "crawl_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False,
                  server_default=sa.text(TENANT)),
        sa.Column("start_url", sa.String(500), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("max_pages", sa.Integer(), nullable=False),
        sa.Column("max_depth", sa.Integer(), nullable=False),
        sa.Column("interval_days", sa.Integer(), nullable=False),
        sa.Column("last_started_at", sa.DateTime(timezone=True)),
        sa.Column("last_finished_at", sa.DateTime(timezone=True)),
        sa.Column("last_status", sa.String(20)),
        sa.Column("last_error", sa.Text()),
        sa.Column("pages_seen", sa.Integer(), nullable=False),
        sa.Column("pages_changed", sa.Integer(), nullable=False),
        sa.Column("pages_removed", sa.Integer(), nullable=False),
        sa.UniqueConstraint("tenant_id", name="uq_crawl_sources_tenant"),
        sa.CheckConstraint("max_pages BETWEEN 1 AND 1000", name="ck_crawl_max_pages"),
        sa.CheckConstraint("max_depth BETWEEN 0 AND 5", name="ck_crawl_max_depth"),
        sa.CheckConstraint("interval_days BETWEEN 1 AND 30", name="ck_crawl_interval"),
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON crawl_sources TO opsagent_app")
    op.execute("GRANT USAGE ON SEQUENCE crawl_sources_id_seq TO opsagent_app")
    op.execute("ALTER TABLE crawl_sources ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON crawl_sources USING (tenant_id = {TENANT}) "
               f"WITH CHECK (tenant_id = {TENANT})")


def downgrade() -> None:
    op.drop_table("crawl_sources")
    op.drop_index("uq_articles_source_url", table_name="articles")
    op.drop_column("articles", "source_url")
    op.drop_column("articles", "source")
