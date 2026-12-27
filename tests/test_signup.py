"""Aşama 6a Task 4: kendi kendine kayıt (e-posta kodu -> yeni şirket, kişi OWNER)."""
import re

from sqlalchemy import text

COOKIE = "__Host-opsagent_session"


def _csrf(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def _signup(c, email, company="Yeni Kırtasiye", description="okul ve ofis malzemesi"):
    page = c.get("/signup")
    return c.post("/signup", data={"email": email, "company_name": company, "description": description,
                                   "csrf_token": _csrf(page.text)})


def _code(mailer) -> str:
    return re.search(r"\b(\d{6})\b", mailer.sent[-1][2]).group(1)


def _verify(c, email, code, form_html):
    return c.post("/signup/verify", data={"email": email, "code": code, "csrf_token": _csrf(form_html)},
                  follow_redirects=False)


def _strip(html, email):
    return re.sub(r'name="csrf_token" value="[^"]+"', "", html.replace(email, "<e>"))


def _session_tenant(as_owner, cookie_value):
    from app.services.auth import sha256_hex
    with as_owner() as s:
        return s.scalar(text("SELECT tenant_id FROM auth_sessions WHERE token_hash = :h"),
                        {"h": sha256_hex(cookie_value)})


def test_signup_same_response_existing_and_new(anon_client, mailer):  # Review Focus 4
    a = _signup(anon_client, "temsilci@example.com")
    b = _signup(anon_client, "yeni@example.com")
    assert (a.status_code, _strip(a.text, "temsilci@example.com")) == \
        (b.status_code, _strip(b.text, "yeni@example.com"))
    assert [m[0] for m in mailer.sent] == ["temsilci@example.com", "yeni@example.com"]


def test_signup_verify_creates_tenant_owner_session(anon_client, mailer, as_owner):
    r = _signup(anon_client, "Kurucu@Example.com")
    v = _verify(anon_client, "kurucu@example.com", _code(mailer), r.text)
    assert v.status_code == 303 and v.headers["location"] == "/app"
    with as_owner() as s:
        tid, kind, _, desc = s.execute(text(
            "SELECT id, kind, name, description FROM tenants WHERE name = 'Yeni Kırtasiye'")).one()
        assert (kind, desc) == ("SIGNUP", "okul ve ofis malzemesi")
        assert s.execute(text("SELECT u.email, m.role FROM memberships m JOIN users u ON u.id = m.user_id "
                              "WHERE m.tenant_id = :t"), {"t": tid}).all() == [("kurucu@example.com", "OWNER")]
        assert s.scalar(text("SELECT count(*) FROM audit_events WHERE tenant_id = :t AND action = 'tenant.created'"),
                        {"t": tid}) == 1
    assert _session_tenant(as_owner, v.cookies[COOKIE]) == tid


def test_signup_existing_user_new_membership(anon_client, mailer, as_owner):  # Review Focus 4
    r = _signup(anon_client, "temsilci@example.com", company="Temsilcinin Şirketi")
    v = _verify(anon_client, "temsilci@example.com", _code(mailer), r.text)
    assert v.status_code == 303
    with as_owner() as s:
        assert s.scalar(text("SELECT count(*) FROM users WHERE lower(email) = 'temsilci@example.com'")) == 1
        roles = s.execute(text("SELECT t.name, m.role FROM memberships m JOIN users u ON u.id = m.user_id "
                               "JOIN tenants t ON t.id = m.tenant_id WHERE u.email = 'temsilci@example.com' "
                               "ORDER BY t.id")).all()
        assert roles == [("Defterix", "AGENT"), ("Temsilcinin Şirketi", "OWNER")]
        new = s.scalar(text("SELECT id FROM tenants WHERE name = 'Temsilcinin Şirketi'"))
    # İki üyelik var ama oturum doğrudan yeni şirkette açılır (şirket seçimi sorulmaz).
    assert _session_tenant(as_owner, v.cookies[COOKIE]) == new


def test_signup_wrong_code_attempts(anon_client, mailer, as_owner):
    r = _signup(anon_client, "deneme@example.com")
    code = _code(mailer)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert _verify(anon_client, "deneme@example.com", wrong, r.text).status_code == 200
    assert _verify(anon_client, "deneme@example.com", code, r.text).status_code == 200  # kod öldü
    with as_owner() as s:
        assert s.scalar(text("SELECT count(*) FROM tenants WHERE name = 'Yeni Kırtasiye'")) == 0


def test_signup_new_code_kills_old(anon_client, mailer):
    r = _signup(anon_client, "iki@example.com")
    first = _code(mailer)
    _signup(anon_client, "iki@example.com")
    if first != _code(mailer):
        assert _verify(anon_client, "iki@example.com", first, r.text).status_code == 200


def test_signup_rate_limited(anon_client, mailer):
    for _ in range(5):
        assert _signup(anon_client, "cok@example.com").status_code == 200
    r = _signup(anon_client, "cok@example.com")
    assert r.status_code == 429 and len(mailer.sent) == 5


def test_signup_csrf(anon_client, mailer):
    anon_client.get("/signup")
    r = anon_client.post("/signup", data={"email": "x@example.com", "company_name": "Firma", "description": "",
                                          "csrf_token": "yanlis"})
    assert r.status_code == 403 and not mailer.sent
    r = anon_client.post("/signup/verify", data={"email": "x@example.com", "code": "123456", "csrf_token": "yanlis"})
    assert r.status_code == 403


def test_signup_company_name_checked(anon_client, mailer):
    r = _signup(anon_client, "kisa@example.com", company=" A ")
    assert r.status_code == 422 and "Şirket adı" in r.text and not mailer.sent


def test_signup_new_tenant_empty(anon_client, mailer, as_owner):
    r = _signup(anon_client, "bos@example.com", company="Bomboş Ltd")
    _verify(anon_client, "bos@example.com", _code(mailer), r.text)
    with as_owner() as s:
        tid = s.scalar(text("SELECT id FROM tenants WHERE name = 'Bomboş Ltd'"))
        for table in ("tickets", "articles", "customers", "plans"):
            assert s.scalar(text(f"SELECT count(*) FROM {table} WHERE tenant_id = :t"), {"t": tid}) == 0


def test_login_page_links_signup(anon_client):
    assert 'href="/signup"' in anon_client.get("/login").text


def test_login_page_has_signup_button(anon_client):
    # Not cümlesindeki küçük bağlantı gözden kaçıyordu (kullanıcı geri bildirimi 27 Aralık): ayrı düğme.
    html = anon_client.get("/login").text
    assert '<a class="btn secondary" href="/signup">Şirketini kaydet</a>' in html


def test_static_assets_cache_busted(anon_client):
    # Tarayıcı eski auth.css'i önbellekten gösterdi (27 Aralık, düğmeler kaydı): adres içerik özetini taşır.
    import hashlib
    from pathlib import Path

    from app.web.templating import static_url
    body = (Path("app/web/static/auth.css")).read_bytes()
    url = static_url("auth.css")
    assert url == f"/static/auth.css?v={hashlib.sha256(body).hexdigest()[:10]}"
    assert f'href="{url}"' in anon_client.get("/login").text


def test_signup_limit_shown_on_code_page(anon_client, mailer, db):
    """Kod incelemesi (28 Aralık): sahip başına SIGNUP sınırı dolunca kod sayfasında mesaj (hata sayfası değil)."""
    from app.services import tenant_fns
    for i in range(3):
        tenant_fns.call(db, "create_tenant", p_email="cok@example.com", p_name=f"Şirket {i}", p_description="",
                        p_kind="SIGNUP")
    r = _signup(anon_client, "cok@example.com")
    v = _verify(anon_client, "cok@example.com", _code(mailer), r.text)
    assert v.status_code == 409 and "şirket sınırına ulaşıldı" in v.text and 'action="/signup/verify"' in v.text
