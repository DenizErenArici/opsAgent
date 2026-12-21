"""Kimlik tabloları (Aşama 1b): platform tablosu (RLS yok), uygulama rolüne en az yetki."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

IDENTITY_TABLES = ("users", "memberships", "login_codes", "auth_sessions", "api_keys", "rate_limits")


def test_identity_tables_have_no_rls(owner_conn):
    # Kiracı bilinmeden okunmaları gerekir (giriş anında kullanıcının şirketleri, API anahtarının şirketi).
    for t in IDENTITY_TABLES:
        assert owner_conn.scalar(text("SELECT relrowsecurity FROM pg_class WHERE relname = :t"), {"t": t}) is False, t


def test_app_role_least_privilege(owner_conn):
    def has(t, p):
        return owner_conn.scalar(text("SELECT has_table_privilege('opsagent_app', :t, :p)"), {"t": t, "p": p})

    # Kullanıcı, üyelik ve anahtar sadece sahip rolüyle (seed, python -m app.admin) oluşur.
    assert not has("users", "INSERT") and not has("memberships", "INSERT") and not has("api_keys", "INSERT")
    assert not has("memberships", "UPDATE") and not has("users", "DELETE")
    assert not has("auth_sessions", "DELETE")  # oturum silinmez, iptal edilir (revoked_at)
    assert has("users", "SELECT") and has("memberships", "SELECT") and has("api_keys", "UPDATE")
    assert has("login_codes", "UPDATE") and has("auth_sessions", "INSERT") and has("rate_limits", "DELETE")


def _user(owner_session, email="yeni.kisi@example.com"):
    return owner_session.scalar(text("INSERT INTO users (email, name) VALUES (:e, 'Yeni') RETURNING id"), {"e": email})


def test_membership_unique_per_tenant(owner_session):
    uid = _user(owner_session)
    owner_session.execute(text("INSERT INTO memberships (user_id, tenant_id, role) VALUES (:u, 1, 'AGENT')"), {"u": uid})
    with pytest.raises(IntegrityError):
        owner_session.execute(text("INSERT INTO memberships (user_id, tenant_id, role) VALUES (:u, 1, 'VIEWER')"),
                              {"u": uid})


def test_role_check_constraint(owner_session):
    uid = _user(owner_session)
    with pytest.raises(IntegrityError):
        owner_session.execute(text("INSERT INTO memberships (user_id, tenant_id, role) VALUES (:u, 1, 'ADMIN')"),
                              {"u": uid})


def test_email_unique_case_insensitive(owner_session):
    _user(owner_session, "Ayni@Example.com")
    with pytest.raises(IntegrityError):
        _user(owner_session, "ayni@example.com")
