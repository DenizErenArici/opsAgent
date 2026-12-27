"""Aşama 6a Task 6: 'Demoyu dene' (tek tık, e-posta yok) ve demo kiracıda kapalı uçlar."""
import re

import pytest
from sqlalchemy import text

from app.core import config

COOKIE = "__Host-opsagent_session"


def _csrf(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def template(db, as_owner):
    from app.core.tenancy import set_tenant
    from seed.demo_template import build
    with as_owner() as s:
        tid = build(s)
    set_tenant(db, 1)
    return tid


def _demo(c):
    page = c.get("/login")
    return c.post("/demo", data={"csrf_token": _csrf(page.text)}, follow_redirects=False)


def _session(as_owner, r):
    from app.services.auth import sha256_hex
    with as_owner() as s:
        return s.execute(text("SELECT a.tenant_id, t.kind, u.email FROM auth_sessions a JOIN tenants t ON t.id = a.tenant_id "
                              "JOIN users u ON u.id = a.user_id WHERE a.token_hash = :h"),
                         {"h": sha256_hex(r.cookies[COOKIE])}).one()


def test_login_page_has_demo_form(anon_client):
    html = anon_client.get("/login").text
    assert 'action="/demo"' in html and 'id="demo"' in html


def test_demo_creates_session_with_data(anon_client, template, as_owner):
    r = _demo(anon_client)
    assert r.status_code == 303 and r.headers["location"] == "/app"
    tid, kind, email = _session(as_owner, r)
    assert kind == "DEMO" and re.fullmatch(r"demo-[0-9a-f]{16}@demo\.invalid", email)
    with as_owner() as s:
        assert s.scalar(text("SELECT count(*) FROM tickets WHERE tenant_id = :t"), {"t": tid}) == \
            s.scalar(text("SELECT count(*) FROM tickets WHERE tenant_id = :t"), {"t": template}) > 0
        assert s.scalar(text("SELECT count(*) FROM audit_events WHERE tenant_id = :t AND action = 'tenant.created'"),
                        {"t": tid}) == 1
    me = anon_client.get("/api/v1/me").json()["data"]
    assert (me["tenant_kind"], me["role"]) == ("DEMO", "OWNER")


def test_demo_rate_limited_per_ip(anon_client, template, monkeypatch):
    monkeypatch.setattr(config, "DEMO_PER_IP", (1, config.DEMO_PER_IP[1]))
    assert _demo(anon_client).status_code == 303
    r = _demo(anon_client)
    assert r.status_code == 429 and COOKIE not in r.cookies


def test_demo_full_503(anon_client, template, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MAX_ACTIVE", 0)
    r = _demo(anon_client)
    assert r.status_code == 503 and "Şu an çok fazla demo açık" in r.text


def test_demo_no_template_503(anon_client, as_owner):
    with as_owner() as s:
        s.execute(text("UPDATE tenants SET kind = 'SEED' WHERE kind = 'TEMPLATE'"))
    r = _demo(anon_client)
    assert r.status_code == 503 and "Demo hazır değil." in r.text


def _outbox(as_owner, tid):
    with as_owner() as s:
        return s.execute(text("SELECT kind, recipient, subject, body FROM demo_outbox WHERE tenant_id = :t ORDER BY id"),
                         {"t": tid}).all()


def _api_post(c, path, body):
    csrf = c.get("/api/v1/me").json()["data"]["csrf_token"]
    return c.post(path, json=body, headers={"X-CSRF-Token": csrf})


def test_demo_invite_only_demo_invalid(anon_client, template, as_owner, mailer):
    """Demoda davet sadece @demo.invalid: gerçek bir kişinin adresiyle hesap açılamasın. E-posta kutuya."""
    tid = _session(as_owner, _demo(anon_client))[0]
    r = _api_post(anon_client, "/api/v1/team/invites", {"email": "ali@gmail.com", "role": "VIEWER"})
    assert r.status_code == 422 and "@demo.invalid" in r.json()["error"]["message"]
    r = _api_post(anon_client, "/api/v1/team/invites", {"email": "ayse@demo.invalid", "role": "AGENT"})
    assert r.status_code == 200 and mailer.sent == []
    [(kind, to, _subject, body)] = _outbox(as_owner, tid)
    assert (kind, to) == ("MAIL", f"ayse.{tid}@demo.invalid") and "/invite/" in body
    assert anon_client.get("/api/v1/team").status_code == 200


def test_demo_invite_code_lands_in_outbox(anon_client, template, as_owner, mailer):
    """Herkese açık davet sayfası (kiracı oturumu yok): kod davetin demo kiracısının kutusuna yazılır."""
    tid = _session(as_owner, _demo(anon_client))[0]
    _api_post(anon_client, "/api/v1/team/invites", {"email": "ayse@demo.invalid", "role": "AGENT"})
    token = re.search(r"/invite/([A-Za-z0-9_-]+)", _outbox(as_owner, tid)[0][3]).group(1)
    anon_client.cookies.delete(COOKIE)  # gizli pencere: demo sahibi oturumu yok
    csrf = _csrf(anon_client.get(f"/invite/{token}").text)
    assert anon_client.post(f"/invite/{token}", data={"csrf_token": csrf}).status_code == 200
    mail = _outbox(as_owner, tid)[-1]
    assert mail[1] == f"ayse.{tid}@demo.invalid" and mail[2] == "OpsAgent giriş kodunuz" and mailer.sent == []
    code = re.search(r"Giriş kodunuz: (\d{6})", mail[3]).group(1)
    r = anon_client.post(f"/invite/{token}/verify", data={"code": code, "csrf_token": csrf}, follow_redirects=False)
    assert r.status_code == 303
    assert _session(as_owner, r)[:3] == (tid, "DEMO", f"ayse.{tid}@demo.invalid")


def _accept(c, as_owner, tid):
    """Kutudaki son daveti gizli pencerede (demo oturumu olmadan) kabul eder; yeni oturum cevabını döner."""
    c.cookies.delete(COOKIE)
    token = re.search(r"/invite/([A-Za-z0-9_-]+)", _outbox(as_owner, tid)[-1][3]).group(1)
    csrf = _csrf(c.get(f"/invite/{token}").text)
    c.post(f"/invite/{token}", data={"csrf_token": csrf})
    code = re.search(r"Giriş kodunuz: (\d{6})", _outbox(as_owner, tid)[-1][3]).group(1)
    return c.post(f"/invite/{token}/verify", data={"code": code, "csrf_token": csrf}, follow_redirects=False)


def test_demo_cannot_invite_another_demos_user(anon_client, template, as_owner, mailer):
    """Güvenlik incelemesi (27 Aralık): demo A1, demo A2'nin davetli kullanıcısını davet edip kodunu kendi
    kutusunda okuyarak o hesapla A2'ye geçemesin. Davet adresi kiracıya özel: aynı ad başka kullanıcı."""
    victim_tid = _session(as_owner, _demo(anon_client))[0]
    _api_post(anon_client, "/api/v1/team/invites", {"email": "ayse@demo.invalid", "role": "OWNER"})
    victim = _session(as_owner, _accept(anon_client, as_owner, victim_tid))[2]
    attacker_tid = _session(as_owner, _demo(anon_client))[0]
    for email in ("ayse@demo.invalid", victim):  # sonuncusu kabul edilir
        assert _api_post(anon_client, "/api/v1/team/invites", {"email": email, "role": "VIEWER"}).status_code == 200
        assert _outbox(as_owner, attacker_tid)[-1][1] != victim
    tid, _kind, user = _session(as_owner, _accept(anon_client, as_owner, attacker_tid))
    assert (tid, user) == (attacker_tid, f"ayse.{victim_tid}.{attacker_tid}@demo.invalid")
    with as_owner() as s:
        tenants = s.scalars(text("SELECT m.tenant_id FROM memberships m JOIN users u ON u.id = m.user_id "
                                 "WHERE u.email = :e"), {"e": user}).all()
    assert tenants == [attacker_tid]


def test_demo_invalid_code_rejected_at_login(anon_client, template, as_owner, db):
    """Davet akışında üretilen kod /login/verify'da geçmez: demo hesapları tekrar giriş yapmaz."""
    from app.services import auth
    email = _session(as_owner, _demo(anon_client))[2]
    code = re.search(r"Giriş kodunuz: (\d{6})", auth.issue_code(db, email, "x")[2]).group(1)
    assert auth.verify_code(db, email, code) is None


def test_demo_clone_drops_tracking_tokens(anon_client, template, as_owner):
    """Şablondaki widget talebinin takip token'ı demoya geçmez: aynı bağlantı her demoda o talebin kopyasını açmasın."""
    with as_owner() as s:
        s.execute(text("UPDATE tickets SET access_hash = repeat('a', 64) "
                       "WHERE id = (SELECT min(id) FROM tickets WHERE tenant_id = :t)"), {"t": template})
    tid = _session(as_owner, _demo(anon_client))[0]
    with as_owner() as s:
        assert s.scalar(text("SELECT count(*) FROM tickets WHERE tenant_id = :t"), {"t": tid}) > 0
        assert s.scalar(text("SELECT count(*) FROM tickets WHERE tenant_id = :t AND access_hash IS NOT NULL"),
                        {"t": tid}) == 0


def test_demo_invalid_login_gets_no_code(anon_client, template, as_owner, db, mailer):
    """Demo hesapları tekrar giriş yapmaz: kod üretilmez, cevap kayıtsız adresle aynı."""
    from app.services import auth
    email = _session(as_owner, _demo(anon_client))[2]
    assert auth.request_code(db, email) is None
    page = anon_client.get("/login")
    known = anon_client.post("/login", data={"email": email, "csrf_token": _csrf(page.text)})
    page = anon_client.get("/login")
    unknown = anon_client.post("/login", data={"email": "yok@example.com", "csrf_token": _csrf(page.text)})
    assert known.status_code == unknown.status_code and mailer.sent == []


def test_outbound_features_open_for_seed_tenant(client):
    assert client.get("/api/v1/webhooks").status_code == 200


def test_demo_webhooks_page_open(anon_client, template):
    """Demoda webhook açık: teslimat ağa değil Giden kutusuna (webhooks.deliver, test_outbox)."""
    _demo(anon_client)
    assert anon_client.get("/api/v1/webhooks").status_code == 200


def test_demo_csrf(anon_client, template, as_owner):
    anon_client.get("/login")
    r = anon_client.post("/demo", data={"csrf_token": "yanlis"}, follow_redirects=False)
    assert r.status_code == 403
    with as_owner() as s:
        assert s.scalar(text("SELECT count(*) FROM tenants WHERE kind = 'DEMO' AND created_at = now()")) == 0


@pytest.mark.parametrize("url,ok", [
    ("http://127.0.0.1:8050/mcp", True), ("http://127.0.0.1:8040/", True), ("http://127.0.0.1:8040/docs/a.html", True),
    ("http://127.0.0.1:8050.evil.com/mcp", False), ("http://127.0.0.1:8051/mcp", False), ("https://127.0.0.1:8040/", False),
    ("http://127.0.0.1:8050/mcpx", False), ("http://127.0.0.1:8050/mcp/", True), ("http://user@127.0.0.1:8040/", False),
    ("http://127.0.0.1:8040", False), ("http://LOCALHOST:8040/", False)])
def test_demo_allow_list_exact_origin_and_path_prefix(url, ok):
    from app.core.egress import demo_allowed
    assert demo_allowed(url) is ok


def test_demo_mcp_and_crawl_only_allow_list(anon_client, template, monkeypatch):
    monkeypatch.setenv("EGRESS_ALLOW_HTTP_LOCAL", "1")
    _demo(anon_client)
    assert anon_client.get("/api/v1/me").json()["data"]["demo_urls"] == list(config.DEMO_EGRESS_ALLOW)
    r = _api_post(anon_client, "/api/v1/mcp-servers", {"label": "Başka", "url": "https://example.com/mcp", "auth": "none"})
    assert r.status_code == 422 and "http://127.0.0.1:8050/mcp" in r.json()["error"]["message"]
    r = _api_post(anon_client, "/api/v1/mcp-servers", {"label": "Örnek", "url": "http://127.0.0.1:8050/mcp", "auth": "none"})
    assert r.status_code == 200, r.text
    csrf = anon_client.get("/api/v1/me").json()["data"]["csrf_token"]
    r = anon_client.put("/api/v1/crawl", json={"start_url": "https://example.com/"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 422
    r = anon_client.put("/api/v1/crawl", json={"start_url": "http://127.0.0.1:8040/"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text


def test_me_demo_urls_empty_for_seed(client):
    assert client.get("/api/v1/me").json()["data"]["demo_urls"] == []


def _widget_key(c):
    return c.get("/api/v1/widget").json()["data"]["public_key"]


def test_demo_start_enables_widget(anon_client, template):
    from urllib.parse import urlsplit
    _demo(anon_client)
    w = anon_client.get("/api/v1/widget").json()["data"]
    u = urlsplit(config.BASE_URL)
    assert w["enabled"] is True and w["allowed_origins"] == [f"{u.scheme}://{u.netloc}"]
    first = w["public_key"]
    anon_client.cookies.clear()
    _demo(anon_client)
    assert _widget_key(anon_client) != first  # her demonun kendi anahtarı


def test_demo_site_page(anon_client, template, db):
    from app.services import widget
    _demo(anon_client)
    key = _widget_key(anon_client)
    r = anon_client.get(f"/demo/site?key={key}")
    assert r.status_code == 200 and 'src="/static/widget.js"' in r.text and f'data-key="{key}"' in r.text
    from app.core.tenancy import set_tenant
    set_tenant(db, 1)  # istek paylaşılan oturumu demo kiracısına çevirdi
    seed_cfg = widget.update_config(db, enabled=True)  # kiracı 1 (SEED) açık widget: örnek sayfa onu göstermez
    assert anon_client.get(f"/demo/site?key={seed_cfg.public_key}").status_code == 404
    assert anon_client.get("/demo/site?key=wk_yok").status_code == 404


def test_demo_widget_end_to_end(anon_client, template, as_owner, mailer):
    from datetime import datetime, timedelta, timezone

    from app.services import intake
    tid = _session(as_owner, _demo(anon_client))[0]
    key = _widget_key(anon_client)
    assert "Giden kutusu" in anon_client.get(f"/w/{key}").text  # form, e-postanın nereye düştüğünü söyler
    stamp = intake.form_stamp(datetime.now(timezone.utc) - timedelta(seconds=10))
    r = anon_client.post(f"/w/{key}/submit", headers={"Origin": config.BASE_URL}, json={
        "email": "ziyaretci@example.org", "contact_name": "Zeynep", "company_name": "Örnek Ltd", "subject": "Fatura",
        "body": "Faturam iki kez kesildi.", "category": "BILLING", "website": "", "stamp": stamp})
    assert r.status_code == 200 and mailer.sent == []
    link = re.search(r"(/w/[^\s]+/verify/[^\s]+)", _outbox(as_owner, tid)[-1][3]).group(1)
    assert anon_client.get(link).status_code in (200, 303)
    assert mailer.sent == [] and _outbox(as_owner, tid)[-1][2].startswith("Talebiniz alındı")  # takip e-postası da kutuda
    with as_owner() as s:
        assert s.scalar(text("SELECT count(*) FROM tickets t JOIN agent_runs r ON r.target_ticket_id = t.id "
                             "WHERE t.tenant_id = :t AND t.channel = 'WIDGET'"), {"t": tid}) == 1


def test_demo_owner_cannot_accept_invite_in_same_browser(anon_client, template, as_owner, mailer):
    """Kod incelemesi (28 Aralık): demo sahibi kendi davetini aynı tarayıcıda kabul etseydi oturumu kapanırdı ve
    demo hesapları tekrar giriş yapamadığı için demoya dönemezdi. Kabul reddedilir, sahip oturumu yerinde kalır."""
    tid, _kind, owner = _session(as_owner, _demo(anon_client))
    _api_post(anon_client, "/api/v1/team/invites", {"email": "ayse@demo.invalid", "role": "VIEWER"})
    token = re.search(r"/invite/([A-Za-z0-9_-]+)", _outbox(as_owner, tid)[-1][3]).group(1)
    page = anon_client.get(f"/invite/{token}")
    assert "gizli pencere" in page.text
    csrf = _csrf(page.text)
    anon_client.post(f"/invite/{token}", data={"csrf_token": csrf})
    code = re.search(r"Giriş kodunuz: (\d{6})", _outbox(as_owner, tid)[-1][3]).group(1)
    r = anon_client.post(f"/invite/{token}/verify", data={"code": code, "csrf_token": csrf}, follow_redirects=False)
    assert r.status_code == 409 and "gizli pencere" in r.text
    assert anon_client.get("/api/v1/me").json()["data"]["display"] == owner


def test_template_rebuild_never_deletes_signup_tenant(db, as_owner):
    """Kod incelemesi (28 Aralık): şablon yeniden kurulurken sadece TEMPLATE silinir; 'demo-sablon' adını almış
    bir müşteri şirketi silinmez (kurulum adı çakıştığı için hata verir)."""
    from sqlalchemy.exc import IntegrityError

    from seed.demo_template import build
    with as_owner() as s:
        s.execute(text("DELETE FROM tenants WHERE kind = 'TEMPLATE'"))
        tid = s.scalar(text("INSERT INTO tenants (slug, name, description, kind) "
                            "VALUES ('demo-sablon', 'Demo Şablon', '', 'SIGNUP') RETURNING id"))
        with pytest.raises(IntegrityError), s.begin_nested():
            build(s)
        assert s.scalar(text("SELECT kind FROM tenants WHERE id = :t"), {"t": tid}) == "SIGNUP"
