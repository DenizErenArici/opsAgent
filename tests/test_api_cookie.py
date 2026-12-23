"""API'yi tarayıcıdan oturum çereziyle kullanma (Aşama 3: React panel). Okuma çerezle; yazma ayrıca
X-CSRF-Token başlığı ister (başka site isteği çerezle gönderttirebilir ama başlık değerini bilemez)."""
import pytest

from app.services import auth

COOKIE = "__Host-opsagent_session"


@pytest.fixture
def browser(anon_client, db):
    user = auth.active_user(db, "temsilci@example.com")
    token, session = auth.create_session(db, user, "127.0.0.1", "pytest")
    anon_client.cookies.set(COOKIE, token)
    anon_client.csrf = session.csrf_token
    return anon_client


def test_api_read_with_session_cookie(browser):
    me = browser.get("/api/v1/me")
    assert me.status_code == 200
    data = me.json()["data"]
    assert data["display"] == "temsilci@example.com" and data["role"] == "AGENT"
    assert data["csrf_token"] == browser.csrf  # SPA yazma isteğine bunu ekler


def test_api_write_with_cookie_needs_csrf_header(browser):
    assert browser.post("/api/v1/agent/runs", json={"question": "Açık talepleri listele"}).status_code == 403
    bad = browser.post("/api/v1/agent/runs", json={"question": "x"}, headers={"X-CSRF-Token": "yanlis"})
    assert bad.status_code == 403


def test_api_write_with_cookie_and_csrf_header_ok(browser):
    r = browser.post("/api/v1/agent/runs", json={"question": "Açık talepleri listele"},
                     headers={"X-CSRF-Token": browser.csrf})
    assert r.status_code == 200 and r.json()["data"]["started_by"] == "temsilci@example.com"


def test_api_without_key_or_cookie_401(anon_client):
    assert anon_client.get("/api/v1/me").status_code == 401


def test_api_key_principal_has_no_csrf(db, anon_client, as_owner):
    from app.admin import create_api_key
    from app.models.enums import Role
    with as_owner():  # anahtar tablosuna sahip rolü yazar (CLI gibi)
        full = create_api_key(db, "defterix", "cerez-testi", Role.VIEWER)
    me = anon_client.get("/api/v1/me", headers={"Authorization": f"Bearer {full}"}).json()["data"]
    assert me["display"] == "api:cerez-testi" and me["csrf_token"] is None
