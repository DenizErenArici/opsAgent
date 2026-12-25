"""Panel CSRF, güvenlik başlıkları, izinli host, CSP uyumlu şablonlar (Aşama 1b Task 5)."""
import re
from pathlib import Path

import pytest

from app.services import auth

TEMPLATES = Path(__file__).parent.parent / "app" / "web" / "templates"
COOKIE = "__Host-opsagent_session"


@pytest.fixture
def logged_in(anon_client, db):
    """Gerçek oturum çereziyle panel istemcisi (temsilci, Defterix); csrf değeri .csrf'de."""
    user = auth.active_user(db, "temsilci@example.com")
    token, session = auth.create_session(db, user, "127.0.0.1", "pytest")
    anon_client.cookies.set(COOKIE, token)
    anon_client.csrf = session.csrf_token
    return anon_client


def test_panel_post_without_csrf_403(logged_in):
    assert logged_in.post("/tickets/1/notes", data={"author": "E", "body": "x"}).status_code == 403


def test_panel_post_wrong_csrf_403(logged_in):
    r = logged_in.post("/tickets/1/notes", data={"author": "E", "body": "x"}, headers={"X-CSRF-Token": "yanlis"})
    assert r.status_code == 403


def test_panel_post_with_csrf_header_ok(logged_in):
    r = logged_in.post("/tickets/1/notes", data={"author": "E", "body": "başlıkla"},
                       headers={"X-CSRF-Token": logged_in.csrf, "HX-Request": "true"})
    assert r.status_code == 200 and "başlıkla" in r.text


def test_panel_post_with_csrf_field_ok(logged_in):  # JS kapalı form: gizli alan
    r = logged_in.post("/tickets/1/notes", data={"author": "E", "body": "alanla", "csrf_token": logged_in.csrf},
                       follow_redirects=False)
    assert r.status_code in (200, 303)


def test_panel_page_carries_csrf_and_tenant_name(logged_in):
    html = logged_in.get("/tickets").text
    assert f'name="csrf_token" value="{logged_in.csrf}"' in html  # çıkış formu
    assert logged_in.csrf in re.search(r'<body[^>]*hx-headers=[^>]*>', html).group(0)
    assert "temsilci@example.com" in html and "Defterix" in html


def test_security_headers_present(anon_client):
    h = anon_client.get("/login").headers
    csp = h["content-security-policy"]
    assert "frame-ancestors 'none'" in csp and "script-src 'self'" in csp and "unsafe-inline" not in csp
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
    assert "strict-transport-security" in h and h["referrer-policy"] == "same-origin"


def test_api_gets_headers_docs_without_csp(anon_client):
    assert "content-security-policy" in anon_client.get("/api/v1/plans").headers
    docs = anon_client.get("/docs").headers
    assert "content-security-policy" not in docs and docs["x-content-type-options"] == "nosniff"


def test_unknown_host_rejected(anon_client):
    assert anon_client.get("/login", headers={"Host": "evil.example"}).status_code == 400


def test_templates_have_no_inline_script_or_style():  # CSP bunları engeller
    for f in TEMPLATES.glob("*.html"):
        assert not re.search(r"<script(?![^>]*\bsrc=)|\sstyle=|\son[a-z]+=", f.read_text("utf-8")), f


# Müşteriye açık widget sayfaları (Aşama 5b): oturum yok, CSRF token'ı yerine Origin kontrolü
# (app/web/widget_routes.py::_check_origin; testler test_widget_routes / test_track).
PUBLIC_TEMPLATES = {"widget_form.html", "track.html"}


def test_every_state_changing_form_has_csrf_field():
    for f in TEMPLATES.glob("*.html"):
        if f.name in PUBLIC_TEMPLATES:
            continue
        for form in re.findall(r"<form[^>]*method=\"post\".*?</form>", f.read_text("utf-8"), re.S):
            assert 'name="csrf_token"' in form, f


def test_testserver_not_hardcoded_in_app():
    """Üretim kodu test host'una bağlı olmasın: testler ALLOWED_HOSTS'u env ile verir."""
    from pathlib import Path
    assert "testserver" not in (Path(__file__).parent.parent / "app" / "main.py").read_text(encoding="utf-8")


def test_agent_runs_limit_from_config():
    from app.core import config, ratelimit
    assert ratelimit.AGENT_RUNS_PER_TENANT[0] == config.AGENT_RUNS_PER_HOUR


def test_unexpected_500_keeps_security_headers(as_role, db, monkeypatch):
    """Beklenmeyen hata en dış katmanda cevaplanırsa başlıklar kaçardı (KNOWN_GAPS 1b); ayrıntı istemciye gitmez."""
    from app.services import quality

    def boom(_s):
        raise RuntimeError("gizli-ic-ayrinti")
    monkeypatch.setattr(quality, "quality", boom)
    r = as_role("VIEWER").get("/api/v1/quality")  # düzeltme öncesi hata istemciye yükseliyordu
    assert r.status_code == 500
    assert r.headers.get("Content-Security-Policy") and r.headers.get("X-Frame-Options") == "DENY"
    assert r.json()["error"]["code"] == "INTERNAL_ERROR" and "gizli" not in r.text
