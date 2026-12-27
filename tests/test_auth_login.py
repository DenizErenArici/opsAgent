"""Panel girişi (Aşama 1b, spec §6.3): e-posta kodu, DB oturumu, şirket seçimi, çıkış."""
import logging
import re
from datetime import timedelta

from sqlalchemy import text

from app.services import auth

COOKIE = "__Host-opsagent_session"
PRE = "__Host-opsagent_precsrf"


def _csrf(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def _request_code(c, email):
    page = c.get("/login")
    return c.post("/login", data={"email": email, "csrf_token": _csrf(page.text)})


def _code(mailer) -> str:
    return re.search(r"\b(\d{6})\b", mailer.sent[-1][2]).group(1)


def _verify(c, email, code, form_html):
    return c.post("/login/verify", data={"email": email, "code": code, "csrf_token": _csrf(form_html)},
                  follow_redirects=False)


def _login(c, mailer, email="temsilci@example.com"):
    r = _request_code(c, email)
    return _verify(c, email, _code(mailer), r.text)


def test_login_flow_single_tenant(anon_client, mailer):
    r = _login(anon_client, mailer)
    assert r.status_code == 303 and r.headers["location"] == "/app"
    cookie = next(h for h in r.headers.get_list("set-cookie") if h.startswith(COOKIE + "="))
    low = cookie.lower()
    assert "httponly" in low and "secure" in low and "samesite=lax" in low and "path=/" in low
    assert "domain=" not in low  # __Host- öneki: alan adı yok, sadece bu host


def test_code_never_leaves_server(anon_client, mailer, caplog):  # Review Focus 1
    caplog.set_level(logging.DEBUG)  # INFO/DEBUG loglarına da sızmasın
    r1 = _request_code(anon_client, "temsilci@example.com")
    code = _code(mailer)
    wrong = "000000" if code != "000000" else "111111"
    r2 = _verify(anon_client, "temsilci@example.com", wrong, r1.text)
    for r in (r1, r2):
        assert code not in r.text and code not in str(r.headers) and code not in str(r.url)
    assert code not in caplog.text


def _strip(html, email):
    return re.sub(r'name="csrf_token" value="[^"]+"', "", html.replace(email, "<e>"))


def test_unknown_email_same_response(anon_client, mailer, db):  # Review Focus 2
    a = _request_code(anon_client, "temsilci@example.com")
    b = _request_code(anon_client, "yok@example.com")
    assert (a.status_code, _strip(a.text, "temsilci@example.com")) == (b.status_code, _strip(b.text, "yok@example.com"))
    assert len(mailer.sent) == 1  # sadece kayıtlı adrese gider
    assert db.scalar(text("SELECT count(*) FROM rate_limits WHERE key LIKE 'code:email:%'")) == 2


def test_code_single_use(anon_client, mailer):
    r = _request_code(anon_client, "temsilci@example.com")
    code = _code(mailer)
    assert _verify(anon_client, "temsilci@example.com", code, r.text).status_code == 303
    assert _verify(anon_client, "temsilci@example.com", code, r.text).status_code == 200  # form, hata mesajıyla


def test_code_expires_after_10_minutes(anon_client, mailer, db):
    r = _request_code(anon_client, "temsilci@example.com")
    db.execute(text("UPDATE login_codes SET expires_at = now() - interval '1 second'"))
    assert _verify(anon_client, "temsilci@example.com", _code(mailer), r.text).status_code == 200


def test_code_ttl_is_10_minutes(anon_client, mailer, db):
    _request_code(anon_client, "temsilci@example.com")
    ttl = db.scalar(text("SELECT expires_at - created_at FROM login_codes ORDER BY id DESC LIMIT 1"))
    assert timedelta(minutes=9, seconds=55) < ttl <= timedelta(minutes=10, seconds=5)


def test_five_wrong_attempts_kill_code(anon_client, mailer):
    r = _request_code(anon_client, "temsilci@example.com")
    code = _code(mailer)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        _verify(anon_client, "temsilci@example.com", wrong, r.text)
    assert _verify(anon_client, "temsilci@example.com", code, r.text).status_code == 200


def test_new_code_invalidates_old(anon_client, mailer):
    _request_code(anon_client, "temsilci@example.com")
    old = _code(mailer)
    r = _request_code(anon_client, "temsilci@example.com")
    new = _code(mailer)
    if old != new:
        assert _verify(anon_client, "temsilci@example.com", old, r.text).status_code == 200
    assert _verify(anon_client, "temsilci@example.com", new, r.text).status_code == 303


def test_code_stored_as_hmac_not_plain(anon_client, mailer, db):
    _request_code(anon_client, "temsilci@example.com")
    stored = db.scalar(text("SELECT code_hash FROM login_codes ORDER BY id DESC LIMIT 1"))
    assert _code(mailer) not in stored and len(stored) == 64


def test_code_request_rate_limited_per_email(anon_client, mailer):
    for _ in range(5):
        assert _request_code(anon_client, "temsilci@example.com").status_code == 200
    assert _request_code(anon_client, "temsilci@example.com").status_code == 429


def test_login_rotates_session_id(anon_client, mailer, db):
    first = _login(anon_client, mailer).cookies[COOKIE]
    second = _login(anon_client, mailer).cookies[COOKIE]
    assert first != second
    assert auth.load_session(db, first) is None  # eski oturum iptal (session fixation)
    assert auth.load_session(db, second) is not None


def test_session_token_stored_hashed(anon_client, mailer, db):
    token = _login(anon_client, mailer).cookies[COOKIE]
    assert db.scalar(text("SELECT count(*) FROM auth_sessions WHERE token_hash = :t"), {"t": token}) == 0


def test_multi_tenant_user_selects_company(anon_client, mailer, db):
    r = _login(anon_client, mailer, "danisman@example.com")
    assert r.headers["location"] == "/select-tenant"
    page = anon_client.get("/select-tenant")
    assert "Defterix" in page.text and "Rezervix" in page.text
    token = _csrf(page.text)
    assert anon_client.post("/select-tenant", data={"tenant_id": 999, "csrf_token": token},
                            follow_redirects=False).status_code == 404
    ok = anon_client.post("/select-tenant", data={"tenant_id": 2, "csrf_token": token}, follow_redirects=False)
    assert ok.status_code == 303 and ok.headers["location"] == "/app"
    assert auth.load_session(db, anon_client.cookies[COOKIE]).tenant_id == 2


def test_select_tenant_requires_csrf(anon_client, mailer):
    _login(anon_client, mailer, "danisman@example.com")
    assert anon_client.post("/select-tenant", data={"tenant_id": 2, "csrf_token": "yanlis"},
                            follow_redirects=False).status_code == 403


def test_disabled_user_gets_no_code(anon_client, mailer, as_owner):
    with as_owner() as s:
        s.execute(text("UPDATE users SET disabled_at = now() WHERE email = 'temsilci@example.com'"))
    _request_code(anon_client, "temsilci@example.com")
    assert mailer.sent == []


def test_session_idle_and_absolute_timeout(anon_client, mailer, db):
    token = _login(anon_client, mailer).cookies[COOKIE]
    db.execute(text("UPDATE auth_sessions SET last_seen_at = now() - interval '3 hours'"))
    assert auth.load_session(db, token) is None
    token = _login(anon_client, mailer).cookies[COOKIE]
    db.execute(text("UPDATE auth_sessions SET expires_at = now() - interval '1 second' WHERE revoked_at IS NULL"))
    assert auth.load_session(db, token) is None


def test_logout_revokes(anon_client, mailer, db):
    token = _login(anon_client, mailer).cookies[COOKIE]
    csrf = db.scalar(text("SELECT csrf_token FROM auth_sessions WHERE revoked_at IS NULL"))
    r = anon_client.post("/logout", data={"csrf_token": csrf}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert auth.load_session(db, token) is None


def test_login_without_precsrf_rejected(anon_client, mailer):
    anon_client.get("/login")
    r = anon_client.post("/login", data={"email": "temsilci@example.com", "csrf_token": "uydurma"})
    assert r.status_code == 403 and mailer.sent == []


class _BrokenMailer:
    def send(self, to, subject, body):
        raise OSError("smtp kapalı")


def test_mail_failure_does_not_reveal_account(anon_client, db, monkeypatch):  # inceleme I-1
    # Gönderim hatası kayıtlı adreste 500, kayıtsızda 200 verirse hesap varlığı sızar; sayaç da geri alınırdı.
    from app.services import auth as auth_service
    monkeypatch.setattr(auth_service, "get_mailer", lambda: _BrokenMailer())
    a = _request_code(anon_client, "temsilci@example.com")
    b = _request_code(anon_client, "yok@example.com")
    assert (a.status_code, _strip(a.text, "temsilci@example.com")) == (b.status_code, _strip(b.text, "yok@example.com"))
    assert a.status_code == 200
    assert db.scalar(text("SELECT count(*) FROM rate_limits WHERE key LIKE 'code:email:%'")) == 2


def test_verify_rate_limited_per_email(anon_client, mailer):  # inceleme I-2: çok IP'li kaba kuvvet
    r = _request_code(anon_client, "temsilci@example.com")
    code = _code(mailer)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(10):
        _verify(anon_client, "temsilci@example.com", wrong, r.text)
    assert _verify(anon_client, "temsilci@example.com", code, r.text).status_code == 429


def test_long_email_does_not_crash(anon_client, mailer):  # inceleme I-3: anahtar 200 karakteri aşıyordu
    long_email = "a" * 240 + "@example.com"
    assert _request_code(anon_client, long_email).status_code == 200


def test_code_page_works_without_js_and_offers_resend(anon_client):
    r = _request_code(anon_client, "temsilci@example.com")
    # JS yoksa tek alan yeter (6 kutu app/web/static/auth.js ile gelir); yeniden gönderme aynı adrese POST.
    assert re.search(r'<input[^>]*name="code"[^>]*data-otp', r.text)
    assert re.search(r'<form method="post" action="/login"[^>]*>', r.text)
    assert 'name="email" value="temsilci@example.com"' in r.text


def test_select_tenant_lists_companies_with_role(anon_client, mailer):
    _login(anon_client, mailer, "danisman@example.com")
    page = anon_client.get("/select-tenant").text
    assert page.count('type="radio" name="tenant_id"') == 2
    assert "Onaylayan" in page or "Temsilci" in page or "İzleyici" in page or "Sahip" in page


def test_invite_code_does_not_kill_login_code(db):
    """Kod incelemesi (28 Aralık): davet kodu istemek aynı kişinin giriş kodunu öldürmez; kodlar amacına bağlı."""
    email = "sahip@example.com"
    login = re.search(r"\b(\d{6})\b", auth.issue_code(db, email, "x")[2]).group(1)
    invite = re.search(r"\b(\d{6})\b", auth.issue_code(db, email, "y", purpose="INVITE")[2]).group(1)
    assert auth.verify_code(db, email, invite) is None  # davet kodu girişte geçmez
    assert auth.verify_code(db, email, login) is not None
    assert auth.check_code(db, email, invite, purpose="INVITE")
