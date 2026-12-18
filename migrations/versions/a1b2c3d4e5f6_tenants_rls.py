"""Kiracılar: tenants tablosu, tenant_id, kiracı bazlı unique/index, uygulama rolü, RLS (Aşama 1a)

- Mevcut satırlar ilk kiracıya (id=1, Defterix) atanır.
- tenant_id varsayılanı oturum ayarından: app.tenant_id (app/core/tenancy.py::set_tenant kurar).
  Ayar yoksa NULL -> NOT NULL hatası: kiracısız kayıt yazılamaz.
- RLS: her kiracı tablosunda tenant_isolation politikası. FORCE yok: tablo sahibi (ops; migration,
  seed) atlar; uygulama rolü opsagent_app sahip/superuser değil, atlayamaz. TRUNCATE verilmez
  (RLS'i atlar). jobs platform kuyruğu: tenant_id taşır, RLS yok (worker tüm kiracıların işini alır).
- Rol şifresi APP_DB_PASSWORD ortam değişkeninden (repoda yok). Downgrade rolü silmez (küme düzeyi).

Revision ID: a1b2c3d4e5f6
Revises: f5a6b7c8d9e0
"""
import os
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "f5a6b7c8d9e0"
branch_labels = None
depends_on = None

TENANT_TABLES = ["plans", "customers", "subscriptions", "tickets", "ticket_messages", "articles",
                 "doc_chunks", "agent_runs", "pending_actions", "agent_steps"]
DEFAULT = "NULLIF(current_setting('app.tenant_id', true), '')::int"
APP_ROLE = "opsagent_app"

# (eski index adı, tablo, yeni kolonlar) — kiracı ilk kolon. GIN/HNSW'ye dokunulmaz.
INDEXES = [
    ("ix_tickets_status_category", "tickets", ["status", "category"]),
    ("ix_tickets_created_at", "tickets", ["created_at"]),
    ("ix_tickets_customer_id", "tickets", ["customer_id"]),
    ("ix_ticket_messages_ticket_id", "ticket_messages", ["ticket_id"]),
    ("ix_pending_actions_run_id", "pending_actions", ["run_id"]),
    ("ix_pending_actions_status", "pending_actions", ["status"]),
]
# (eski unique kısıtı, tablo, kolon, yeni kısıt adı)
UNIQUES = [
    ("plans_code_key", "plans", "code", "uq_plans_tenant_code"),
    ("customers_email_key", "customers", "email", "uq_customers_tenant_email"),
    ("articles_slug_key", "articles", "slug", "uq_articles_tenant_slug"),
]


def upgrade() -> None:
    password = os.environ.get("APP_DB_PASSWORD", "").strip()
    if not password:
        raise RuntimeError("APP_DB_PASSWORD yok: .env'e uygulama rolünün şifresini ekle (plan Task 0).")

    op.create_table(
        "tenants",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
    )
    op.execute("INSERT INTO tenants (id, slug, name, description) VALUES "
               "(1, 'defterix', 'Defterix', 'küçük işletmeler için bulut ön muhasebe')")
    op.execute("SELECT setval(pg_get_serial_sequence('tenants', 'id'), 1)")

    for t in [*TENANT_TABLES, "jobs"]:
        op.add_column(t, sa.Column("tenant_id", sa.Integer(), nullable=True))
        op.execute(f"UPDATE {t} SET tenant_id = 1")
        op.alter_column(t, "tenant_id", nullable=False, server_default=sa.text(DEFAULT))
        op.create_foreign_key(f"fk_{t}_tenant_id", t, "tenants", ["tenant_id"], ["id"])

    for old, table, col, new in UNIQUES:
        op.drop_constraint(old, table, type_="unique")
        op.create_unique_constraint(new, table, ["tenant_id", col])
    op.drop_index("uq_subscriptions_active", table_name="subscriptions")
    op.create_index("uq_subscriptions_active", "subscriptions", ["tenant_id", "customer_id"],
                    unique=True, postgresql_where=sa.text("ended_at IS NULL"))
    for name, table, cols in INDEXES:
        op.drop_index(name, table_name=table)
        op.create_index(name, table, ["tenant_id", *cols])
    op.create_index("ix_agent_runs_created_at", "agent_runs", ["tenant_id", "created_at"])

    # Uygulama rolü. Şifre SQL'e çıplak gömülmez: komutu sunucu format('%L') ile kaçışlayarak üretir
    # (DO bloğu parametre alamıyor), sonra çalıştırılır. Rol varsa şifresi güncellenir.
    bind = op.get_bind()
    verb = "ALTER" if bind.scalar(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"),
                                  {"r": APP_ROLE}) else "CREATE"
    stmt = bind.scalar(sa.text(f"SELECT format('{verb} ROLE {APP_ROLE} LOGIN NOSUPERUSER "
                               f"NOBYPASSRLS PASSWORD %L', CAST(:pw AS text))"), {"pw": password})
    bind.exec_driver_sql(stmt)
    op.execute(f"GRANT CONNECT ON DATABASE {bind.engine.url.database} TO {APP_ROLE}")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join([*TENANT_TABLES, 'jobs'])} "
               f"TO {APP_ROLE}")
    op.execute(f"GRANT SELECT ON tenants TO {APP_ROLE}")
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}")

    for t in TENANT_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {t} "
                   f"USING (tenant_id = {DEFAULT}) WITH CHECK (tenant_id = {DEFAULT})")


def downgrade() -> None:
    for t in TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
        op.execute(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {APP_ROLE}")
    op.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {APP_ROLE}")

    op.drop_index("ix_agent_runs_created_at", table_name="agent_runs")
    for name, table, cols in INDEXES:
        op.drop_index(name, table_name=table)
        op.create_index(name, table, cols)
    op.drop_index("uq_subscriptions_active", table_name="subscriptions")
    op.create_index("uq_subscriptions_active", "subscriptions", ["customer_id"], unique=True,
                    postgresql_where=sa.text("ended_at IS NULL"))
    # Downgrade ikinci kiracının satırlarını siler: tek kiracılı şemada global unique'ler çakışır.
    for t in reversed([*TENANT_TABLES, "jobs"]):
        op.execute(f"DELETE FROM {t} WHERE tenant_id <> 1")
    for old, table, col, new in UNIQUES:
        op.drop_constraint(new, table, type_="unique")
        op.create_unique_constraint(old, table, [col])
    for t in [*TENANT_TABLES, "jobs"]:
        op.drop_constraint(f"fk_{t}_tenant_id", t, type_="foreignkey")
        op.drop_column(t, "tenant_id")
    op.drop_table("tenants")
