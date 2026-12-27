"""Aşama 6a Task 5: ekip daveti (e-postayla bağlantı + kod) ve Ekip API'si (sadece sahip)."""
import re

from sqlalchemy import text

from app.models.enums import Role
from app.services.auth import sha256_hex

COOKIE = "__Host-opsagent_session"
INVALID = "Davet geçersiz ya da süresi dolmuş."


def _csrf(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def _invite(c, email="yeni.uye@example.com", role="APPROVER"):
    r = c.post("/api/v1/team/invites", json={"email": email, "role": role})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _invite_db(db, email="yeni.uye@example.com", role=Role.APPROVER) -> str:
    """Davet servisle (client ve anon_client aynı testte birlikte kullanılamaz: ikisi de oturum bağımlılığını ezer)."""
    from app.services import team
    return team.invite(db, email, role, "sahip@example.com")[1]


def _token(mailer) -> str:
    return re.search(r"/invite/([A-Za-z0-9_-]+)", mailer.sent[-1][2]).group(1)


def _code(mailer) -> str:
    return re.search(r"\b(\d{6})\b", mailer.sent[-1][2]).group(1)


def _accept(anon, mailer, token, email):
    page = anon.get(f"/invite/{token}")
    sent = anon.post(f"/invite/{token}", data={"csrf_token": _csrf(page.text)})
    return anon.post(f"/invite/{token}/verify", data={"code": _code(mailer), "csrf_token": _csrf(sent.text)},
                     follow_redirects=False), page, sent


def test_invite_flow_end_to_end(anon_client, db, mailer, as_owner):
    token = _invite_db(db)
    r, page, _ = _accept(anon_client, mailer, token, "yeni.uye@example.com")
    assert "Defterix" in page.text and "yeni.uye@example.com" in page.text
    assert mailer.sent[-1][0] == "yeni.uye@example.com"  # kod davetteki adrese
    assert r.status_code == 303 and r.headers["location"] == "/app"
    with as_owner() as s:
        assert s.execute(text("SELECT m.tenant_id, m.role FROM memberships m JOIN users u ON u.id = m.user_id "
                              "WHERE u.email = 'yeni.uye@example.com'")).all() == [(1, "APPROVER")]
        assert s.scalar(text("SELECT tenant_id FROM auth_sessions WHERE token_hash = :h"),
                        {"h": sha256_hex(r.cookies[COOKIE])}) == 1
        assert s.scalar(text("SELECT count(*) FROM audit_events WHERE action = 'invite.accepted'")) == 1
    again = anon_client.get(f"/invite/{token}")  # tek kullanımlık
    assert INVALID in again.text


def test_invite_other_email_rejected(anon_client, db, mailer, as_owner):
    """Bağlantı başkasının eline geçse de kod davetteki adrese gider: başka adres kabul edemez."""
    token = _invite_db(db)
    page = anon_client.get(f"/invite/{token}")
    sent = anon_client.post(f"/invite/{token}", data={"csrf_token": _csrf(page.text), "email": "baska@example.com"})
    assert mailer.sent[-1][0] == "yeni.uye@example.com"
    r = anon_client.post(f"/invite/{token}/verify", data={"code": "000000", "csrf_token": _csrf(sent.text)},
                         follow_redirects=False)
    assert r.status_code == 200
    with as_owner() as s:
        assert s.scalar(text("SELECT count(*) FROM users WHERE email = 'baska@example.com'")) == 0


def test_invite_token_not_stored_raw(client, mailer, as_owner):
    _invite(client)
    assert mailer.sent[-1][0] == "yeni.uye@example.com" and "Defterix" in mailer.sent[-1][1]
    token = _token(mailer)
    with as_owner() as s:
        stored = s.scalar(text("SELECT token_hash FROM invites WHERE email = 'yeni.uye@example.com'"))
    assert stored == sha256_hex(token) and token not in stored


def test_reinvite_revokes_previous(client, mailer, as_owner):
    _invite(client)
    first = _token(mailer)
    _invite(client, role="VIEWER")
    with as_owner() as s:
        assert s.scalar(text("SELECT revoked_at IS NOT NULL FROM invites WHERE token_hash = :h"),
                        {"h": sha256_hex(first)})
    invites = client.get("/api/v1/team").json()["data"]["invites"]
    assert [(i["email"], i["role"]) for i in invites] == [("yeni.uye@example.com", "VIEWER")]


def test_invite_existing_member_conflict(client, mailer):
    r = client.post("/api/v1/team/invites", json={"email": "Onay@example.com", "role": "VIEWER"})
    assert r.status_code == 409 and not mailer.sent


def test_revoke_invite(client, mailer, as_owner):
    inv = _invite(client)
    assert client.delete(f"/api/v1/team/invites/{inv['id']}").status_code == 200
    assert client.get("/api/v1/team").json()["data"]["invites"] == []
    assert client.delete(f"/api/v1/team/invites/{inv['id']}").status_code == 404  # ikinci kez yok
    with as_owner() as s:
        assert s.scalar(text("SELECT count(*) FROM audit_events WHERE action = 'invite.revoked'")) == 1


def test_team_lists_members_and_changes_role(client):
    members = {m["email"]: m for m in client.get("/api/v1/team").json()["data"]["members"]}
    assert members["sahip@example.com"]["role"] == "OWNER" and members["izleyici@example.com"]["role"] == "VIEWER"
    uid = members["izleyici@example.com"]["user_id"]
    assert client.patch(f"/api/v1/team/members/{uid}", json={"role": "AGENT"}).status_code == 200
    assert client.delete(f"/api/v1/team/members/{uid}").status_code == 200
    emails = {m["email"] for m in client.get("/api/v1/team").json()["data"]["members"]}
    assert "izleyici@example.com" not in emails


def test_team_api_owner_only(as_role):
    c = as_role(Role.APPROVER)
    assert c.get("/api/v1/team").status_code == 403
    assert c.post("/api/v1/team/invites", json={"email": "x@example.com", "role": "VIEWER"}).status_code == 403


def test_last_owner_api_conflict(client):  # Review Focus 5
    members = {m["email"]: m["user_id"] for m in client.get("/api/v1/team").json()["data"]["members"]}
    r = client.patch(f"/api/v1/team/members/{members['sahip@example.com']}", json={"role": "VIEWER"})
    assert r.status_code == 409 and "son sahibi" in r.json()["error"]["message"]
    r = client.delete(f"/api/v1/team/members/{members['sahip@example.com']}")
    assert r.status_code == 409


def test_invite_page_same_message_for_all_invalid_states(anon_client, db, as_owner):
    tokens = {state: _invite_db(db, email=f"{state}@example.com") for state in ("used", "expired", "revoked")}
    with as_owner() as s:
        s.execute(text("UPDATE invites SET accepted_at = now() WHERE email = 'used@example.com'"))
        s.execute(text("UPDATE invites SET expires_at = now() - interval '1 second' WHERE email = 'expired@example.com'"))
        s.execute(text("UPDATE invites SET revoked_at = now() WHERE email = 'revoked@example.com'"))
    pages = [anon_client.get(f"/invite/{t}") for t in [*tokens.values(), "yok-boyle-bir-davet"]]
    assert len({(p.status_code, re.sub(r'name="csrf_token" value="[^"]+"', "", p.text)) for p in pages}) == 1
    assert INVALID in pages[0].text


def test_other_tenant_member_and_invite_look_missing(tenant2, client, db, as_owner):
    """Başka şirketin üyesi ya da daveti, hiç olmayan id ile aynı cevabı alır (sızıntı matrisi API_TEAM)."""
    from app.core.tenancy import set_tenant
    with as_owner() as s:
        rez_user = s.scalar(text("SELECT m.user_id FROM memberships m JOIN users u ON u.id = m.user_id "
                                 "WHERE m.tenant_id = 2 AND u.email = 'sahip.rezervix@example.com'"))
    set_tenant(db, 2)
    from app.services import team
    rez_invite = team.invite(db, "rez.davet@example.com", Role.VIEWER, "x")[0].id
    set_tenant(db, 1)
    for path in (f"/api/v1/team/members/{rez_user}", "/api/v1/team/members/999999"):
        r = client.patch(path, json={"role": "VIEWER"})
        assert (r.status_code, r.json()["error"]["message"]) == (409, "Kişi bu şirkette üye değil.")
    assert client.delete(f"/api/v1/team/invites/{rez_invite}").status_code == 404
    assert client.delete("/api/v1/team/invites/999999").status_code == 404
    assert "rez.davet@example.com" not in client.get("/api/v1/team").text
