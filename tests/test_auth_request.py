"""Her istekte kimlik (Aşama 1b Task 4): panel çerezi, API anahtarı, roller, ajan hız sınırı."""
import pytest
from sqlalchemy import text

from app import admin
from app.models.enums import Role
from app.services import auth

COOKIE = "__Host-opsagent_session"
ID_OFFSET = 1_000_000


def _session_cookie(db, email="temsilci@example.com") -> dict:
    user = auth.active_user(db, email)
    token, _ = auth.create_session(db, user, "127.0.0.1", "pytest")
    return {COOKIE: token}


def _bearer(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"}


@pytest.fixture
def key_for(as_owner):
    def make(slug="rezervix", role=Role.VIEWER, name="test") -> str:
        with as_owner() as s:
            return admin.create_api_key(s, slug, name, role)
    return make


def test_panel_without_session_redirects(anon_client):
    r = anon_client.get("/tickets", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_api_without_key_401(anon_client):
    r = anon_client.get("/api/v1/tickets")
    assert r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHORIZED"
    assert r.headers["www-authenticate"] == "Bearer"


def test_api_key_scopes_tenant(anon_client, key_for):
    r = anon_client.get("/api/v1/tickets", params={"limit": 100}, headers=_bearer(key_for()))
    ids = [t["id"] for t in r.json()["data"]]
    assert r.status_code == 200 and ids and all(i >= ID_OFFSET for i in ids)


def test_revoked_key_401(anon_client, key_for, as_owner):
    key = key_for()
    with as_owner() as s:
        admin.revoke_api_key(s, key.split("_")[1])
    assert anon_client.get("/api/v1/tickets", headers=_bearer(key)).status_code == 401


def test_wrong_secret_same_prefix_401(anon_client, key_for):
    prefix = key_for().split("_")[1]
    for bad in (f"oa_{prefix}_yanlisgizliyanlisgizli", f"oa_{prefix}", "oa_", "rastgele", ""):
        assert anon_client.get("/api/v1/tickets", headers=_bearer(bad)).status_code == 401


def test_api_bad_key_does_not_fall_back_to_cookie(anon_client, db):
    # Aşama 3 (DECISIONS #46): API çerezi kabul eder (React), ama Authorization başlığı varsa
    # yalnızca anahtar geçerlidir: geçersiz anahtar + geçerli çerez yine 401.
    anon_client.cookies.update(_session_cookie(db))
    assert anon_client.get("/api/v1/tickets").status_code == 200
    r = anon_client.get("/api/v1/tickets", headers={"Authorization": "Bearer oa_yok_yok"})
    assert r.status_code == 401


def test_panel_with_session_works(anon_client, db):
    anon_client.cookies.update(_session_cookie(db))
    assert anon_client.get("/tickets").status_code == 200


def test_expired_session_htmx_redirects(anon_client, db):  # Review Focus 3
    anon_client.cookies.update(_session_cookie(db))
    db.execute(text("UPDATE auth_sessions SET expires_at = now() - interval '1 second'"))
    r = anon_client.get("/tickets", headers={"HX-Request": "true"}, follow_redirects=False)
    assert r.headers["HX-Redirect"] == "/login" and "<form" not in r.text


def test_removed_membership_rejected_next_request(anon_client, db, as_owner):  # Review Focus 4
    anon_client.cookies.update(_session_cookie(db))
    assert anon_client.get("/tickets").status_code == 200
    with as_owner() as s:
        s.execute(text("DELETE FROM memberships WHERE user_id = (SELECT id FROM users "
                       "WHERE email = 'temsilci@example.com')"))
    r = anon_client.get("/tickets", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_session_without_tenant_goes_to_select(anon_client, db):
    anon_client.cookies.update(_session_cookie(db, "danisman@example.com"))  # iki şirket: seçim yok
    r = anon_client.get("/tickets", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/select-tenant"


def test_viewer_cannot_write(as_role):
    c = as_role(Role.VIEWER)
    assert c.get("/api/v1/tickets/1").status_code == 200
    assert c.patch("/api/v1/tickets/1", json={"priority": "LOW"}).status_code == 403
    assert c.post("/tickets/1/notes", data={"body": "not"}).status_code == 403


def test_agent_cannot_approve(as_role, db, drain):
    from app.models.enums import TicketStatus
    from app.services import tickets as tickets_service

    t = tickets_service.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]
    agent = as_role(Role.AGENT)
    assert agent.post("/api/v1/agent/runs", json={"question": f"Talep {t.id} durumunu çözüldü yap"}).status_code == 200
    drain()
    (action,) = agent.get("/api/v1/agent/pending-actions").json()["data"]
    url = f"/api/v1/agent/pending-actions/{action['id']}/approve"
    assert agent.post(url, json={}).status_code == 403
    r = as_role(Role.APPROVER).post(url, json={})
    assert r.status_code == 200 and r.json()["data"]["decided_by"] == "onay@example.com"


def test_agent_runs_rate_limited_per_tenant(as_role, monkeypatch):
    from app.core import ratelimit

    monkeypatch.setattr(ratelimit, "AGENT_RUNS_PER_TENANT", (2, ratelimit.AGENT_RUNS_PER_TENANT[1]))
    c = as_role(Role.AGENT)
    codes = [c.post("/api/v1/agent/runs", json={"question": "açık talepler"}).status_code for _ in range(3)]
    assert codes[2] == 429 and codes[:2] != [429, 429]


def test_removed_from_current_tenant_goes_to_select(anon_client, db, as_owner):
    """İki şirketli kullanıcı birinden çıkarılınca girişe değil şirket seçimine düşer."""
    user = auth.active_user(db, "danisman@example.com")
    token, session = auth.create_session(db, user, "127.0.0.1", "pytest")
    session.tenant_id = 1
    anon_client.cookies.set(COOKIE, token)
    assert anon_client.get("/tickets").status_code == 200
    with as_owner() as s:
        s.execute(text("DELETE FROM memberships WHERE tenant_id = 1 AND user_id = :u"), {"u": user.id})
    r = anon_client.get("/tickets", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/select-tenant"
