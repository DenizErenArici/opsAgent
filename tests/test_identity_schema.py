"""Kimlik tabloları (Aşama 1b): platform tablosu (RLS yok), uygulama rolüne en az yetki."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

IDENTITY_TABLES = ("users", "memberships", "login_codes", "auth_sessions", "api_keys", "rate_limits")


def test_rls_only_on_users_and_memberships(owner_conn):
    # Kiracı bilinmeden okunurlar (giriş anı, API anahtarı): kiracı RLS'i yok. users/memberships'te
    # "kendi satırın" RLS'i var (DECISIONS #42); diğerleri gizli token/özetle bulunur.
    for t in IDENTITY_TABLES:
        rls = owner_conn.scalar(text("SELECT relrowsecurity FROM pg_class WHERE relname = :t"), {"t": t})
        assert rls is (t in ("users", "memberships")), t


def _set(db, name, value):
    db.execute(text("SELECT set_config(:n, :v, true)"), {"n": name, "v": value})


def _emails(db):
    return set(db.scalars(text("SELECT email FROM users")))


def test_app_role_sees_no_user_without_identity(db):
    assert _emails(db) == set() and db.scalar(text("SELECT count(*) FROM memberships")) == 0


def test_login_email_shows_only_that_user(db):
    _set(db, "app.login_email", "temsilci@example.com")
    assert _emails(db) == {"temsilci@example.com"}
    # Girişte üyeliği de görünür (active_user "en az bir şirkette üye" diye bakar).
    assert db.scalar(text("SELECT count(*) FROM memberships")) == 1


def test_user_id_shows_only_own_rows(db, as_owner):
    with as_owner() as s:
        uid = s.scalar(text("SELECT id FROM users WHERE email = 'danisman@example.com'"))
    _set(db, "app.user_id", str(uid))
    assert _emails(db) == {"danisman@example.com"}
    assert set(db.scalars(text("SELECT user_id FROM memberships"))) == {uid}
    assert db.scalar(text("SELECT count(*) FROM memberships")) == 2  # iki şirket


def test_app_role_least_privilege(owner_conn):
    def has(t, p):
        return owner_conn.scalar(text("SELECT has_table_privilege('opsagent_app', :t, :p)"), {"t": t, "p": p})

    # Kullanıcı, üyelik ve anahtar sadece sahip rolüyle (seed, python -m app.admin) oluşur.
    assert not has("users", "INSERT") and not has("memberships", "INSERT") and not has("api_keys", "INSERT")
    assert not has("memberships", "UPDATE") and not has("users", "DELETE")
    assert not has("auth_sessions", "DELETE")  # oturum silinmez, iptal edilir (revoked_at)
    assert has("users", "SELECT") and has("memberships", "SELECT")  # api_keys: kolon düzeyi (ayrı test)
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


def test_api_key_only_last_used_updatable(owner_conn):
    def col(c):
        return owner_conn.scalar(text("SELECT has_column_privilege('opsagent_app', 'api_keys', :c, 'UPDATE')"),
                                 {"c": c})
    assert col("last_used_at") and not col("revoked_at") and not col("role") and not col("key_hash")
