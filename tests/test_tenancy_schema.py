"""Kiracı şeması (Aşama 1a, Task 1): her kiracı tablosunda tenant_id + RLS politikası, uygulama rolü
RLS'i atlayamaz. Katalog sorguları sahip (ops) bağlantısıyla; her test sonunda rollback."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.models.tables import TENANT_TABLES


def test_every_tenant_table_has_policy(owner_conn):
    for t in TENANT_TABLES:
        rls = owner_conn.scalar(text("SELECT relrowsecurity FROM pg_class WHERE relname = :t"),
                                {"t": t})
        pol = owner_conn.scalar(text("SELECT count(*) FROM pg_policies WHERE tablename = :t "
                                     "AND policyname = 'tenant_isolation'"), {"t": t})
        assert rls and pol == 1, t


def test_app_role_cannot_bypass_rls(owner_conn):
    row = owner_conn.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles "
                                  "WHERE rolname = 'opsagent_app'")).one()
    assert tuple(row) == (False, False)
    owners = owner_conn.scalars(text("SELECT DISTINCT tableowner FROM pg_tables "
                                     "WHERE schemaname = 'public'")).all()
    assert "opsagent_app" not in owners


def test_app_role_cannot_truncate(owner_conn):
    # TRUNCATE RLS'i atlar: uygulama rolünde olmamalı.
    assert owner_conn.scalar(text(
        "SELECT has_table_privilege('opsagent_app', 'tickets', 'TRUNCATE')")) is False


def test_tenant_id_columns_not_null_with_setting_default(owner_conn):
    for t in [*TENANT_TABLES, "jobs"]:
        nullable, default = owner_conn.execute(text(
            "SELECT is_nullable, column_default FROM information_schema.columns "
            "WHERE table_name = :t AND column_name = 'tenant_id'"), {"t": t}).one()
        assert nullable == "NO" and "app.tenant_id" in default, t


def test_same_email_allowed_in_two_tenants(owner_conn):
    # Boş bir kiracı lazım: saas profilinde 1..1000 dolu, sabit id çakışır.
    tid = owner_conn.scalar(text("SELECT max(id) + 1 FROM tenants"))
    owner_conn.execute(text("INSERT INTO tenants (id, slug, name, description) "
                            "VALUES (:t, 'test-kiraci', 'Test', 'test')"), {"t": tid})
    email = owner_conn.scalar(text("SELECT email FROM customers WHERE tenant_id = 1 LIMIT 1"))
    insert = text("INSERT INTO customers (tenant_id, company_name, contact_name, email) "
                  "VALUES (:t, 'X', 'Y', :e)")
    owner_conn.execute(insert, {"t": tid, "e": email})  # başka kiracıda aynı e-posta: serbest
    with pytest.raises(IntegrityError):
        with owner_conn.begin_nested():
            owner_conn.execute(insert, {"t": 1, "e": email})  # aynı kiracıda ikinci kez: yasak


def test_every_table_with_tenant_id_has_rls(owner_conn):
    # TENANT_TABLES ilk migration'ın listesi; sonradan gelen kiracı tabloları (webhook, crawl, mcp) da kapsansın.
    tables = owner_conn.scalars(text(
        "SELECT c.table_name FROM information_schema.columns c JOIN information_schema.tables t "
        "ON t.table_name = c.table_name AND t.table_schema = c.table_schema "
        "WHERE c.table_schema = 'public' AND c.column_name = 'tenant_id' AND t.table_type = 'BASE TABLE'")).all()
    assert "mcp_servers" in tables
    no_rls = [t for t in tables if not owner_conn.scalar(
        text("SELECT relrowsecurity FROM pg_class WHERE relname = :t"), {"t": t})]
    # Bilerek RLS'siz platform tabloları (kiracı bilinmeden okunur): kimlik tabloları (migration b2c3d4e5f6a7,
    # DECISIONS 1b), jobs kuyruğu (worker kiracısız uyanır, DECISIONS 1a), widget_configs (herkese açık istek
    # kiracıyı buradan bulur, migration e1f2a3b4c5d6). Yeni tablo buraya ancak gerekçesi yazılarak eklenir.
    assert sorted(no_rls) == ["api_keys", "auth_sessions", "jobs", "widget_configs"]
