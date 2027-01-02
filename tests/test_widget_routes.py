"""Aşama 5b Task 3: herkese açık form sayfası, gönderim ucu, kiracıya özel frame-ancestors."""
import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core import config
from app.models.tables import Customer, WidgetSubmission
from app.services import intake, widget


@pytest.fixture
def cfg(db):
    c = widget.get_config(db)
    widget.update_config(db, enabled=True, allowed_origins=["https://ornek.com"])
    db.commit()
    return c


def _form(email, **kw):
    stamp = intake.form_stamp(datetime.now(timezone.utc) - timedelta(seconds=10))
    return {"email": email, "contact_name": "Ayşe", "company_name": "Yeni Ltd", "subject": "Fatura",
            "body": "İki kez kesildi.", "category": "BILLING", "website": "", "stamp": stamp, **kw}


def _post(client, key, data, origin=None):
    return client.post(f"/w/{key}/submit", json=data, headers={"Origin": origin or config.BASE_URL})


def _subs(db) -> int:
    return db.scalar(select(func.count()).select_from(WidgetSubmission))


def test_form_page_frame_ancestors_from_config(anon_client, cfg):
    r = anon_client.get(f"/w/{cfg.public_key}")
    assert r.status_code == 200
    csp = r.headers["content-security-policy"]
    assert "frame-ancestors 'self' https://ornek.com;" in csp and "'none'" not in csp
    assert "x-frame-options" not in r.headers
    assert 'name="website"' in r.text and 'name="stamp"' in r.text
    assert "<script>" not in r.text and " style=" not in r.text  # CSP: satır içi yok


def test_form_page_without_origins_only_self(anon_client, db, cfg):
    widget.update_config(db, allowed_origins=[])
    db.commit()
    r = anon_client.get(f"/w/{cfg.public_key}")  # dış site yok; paneldeki önizleme (aynı köken) çalışır
    assert "frame-ancestors 'self';" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "SAMEORIGIN"


def test_other_routes_keep_deny(anon_client, cfg):
    r = anon_client.get("/login")
    assert r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_disabled_or_old_key_404(anon_client, db, cfg):
    old = cfg.public_key
    widget.rotate_key(db)
    db.commit()
    assert anon_client.get(f"/w/{old}").status_code == 404
    assert _post(anon_client, old, _form("a@example.com")).status_code == 404
    widget.update_config(db, enabled=False)
    db.commit()
    assert anon_client.get(f"/w/{cfg.public_key}").status_code == 404
    assert _post(anon_client, cfg.public_key, _form("a@example.com")).status_code == 404
    assert _subs(db) == 0


def test_submit_wrong_origin_403(anon_client, db, cfg, mailer):
    assert _post(anon_client, cfg.public_key, _form("a@example.com"), origin="https://kotu.example").status_code == 403
    assert anon_client.post(f"/w/{cfg.public_key}/submit", json=_form("a@example.com")).status_code == 403
    assert _subs(db) == 0


def test_submit_same_response_known_and_unknown(anon_client, db, cfg, mailer):
    known = db.scalars(select(Customer).order_by(Customer.id)).first()
    a = _post(anon_client, cfg.public_key, _form(known.email))
    b = _post(anon_client, cfg.public_key, _form("yabanci@example.com"))
    bot = _post(anon_client, cfg.public_key, _form("bot@example.com", website="x"))
    assert a.status_code == b.status_code == bot.status_code == 200
    assert a.json() == b.json() == bot.json()
    assert a.json()["data"]["message"] == intake.RECEIVED
    assert _subs(db) == 2


def test_submit_invalid_returns_json_422(anon_client, cfg, mailer):
    r = _post(anon_client, cfg.public_key, _form("adres-yok"))
    assert r.status_code == 422 and r.json()["error"]["message"] == "E-posta adresi geçersiz."


def test_unknown_key_page_is_public_message_not_panel(anon_client):
    r = anon_client.get("/w/wk_yok")
    assert r.status_code == 404 and "/static/widget.css" in r.text


def test_widget_js_served(anon_client):
    r = anon_client.get("/static/widget.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert re.search(r"opsagent:close", r.text)


def test_form_page_has_done_panel_and_dev_mail_note_only_in_console_mode(anon_client, cfg, monkeypatch):
    """Gönderim sonrası paneli: ne yapılacağı yazar; geliştirme notu sadece MAILER=console'da."""
    monkeypatch.setattr(config, "MAILER", "console")
    page = anon_client.get(f"/w/{cfg.public_key}").text
    assert "E-postanızı kontrol edin" in page and 'id="done-email"' in page and 'id="again"' in page
    assert "sunucu konsoluna yazıldı" in page
    monkeypatch.setattr(config, "MAILER", "smtp")
    assert "sunucu konsoluna yazıldı" not in anon_client.get(f"/w/{cfg.public_key}").text


def test_widget_css_hidden_beats_display_rules(anon_client):
    """form { display: grid } 'hidden' özniteliğini eziyordu: gönderimden sonra form görünür kalıyordu."""
    css = anon_client.get("/static/widget.css").text
    assert re.search(r"\[hidden\]\s*\{\s*display:\s*none\s*!important", css)


def test_accepted_widget_ticket_run_is_bound_to_that_ticket(db, cfg, mailer):
    """Widget'tan açılan talebin ajan görevi sadece o talebe yazabilir (agent_runs.target_ticket_id)."""
    from app.models.tables import AgentRun
    known = db.scalars(select(Customer).order_by(Customer.id)).first()
    sub = WidgetSubmission(email=known.email, contact_name="A", company_name="B", subject="Benzersiz konu 9f3",
                           body="Tamamen yeni bir sorun 9f3 açıklaması.", category="OTHER", status="UNVERIFIED", ip_hash="x")
    db.add(sub)
    db.flush()
    ticket, _ = intake.accept(db, sub, tenant_slug="defterix", customer=known)
    run = db.scalars(select(AgentRun).order_by(AgentRun.created_at.desc())).first()
    assert run.target_ticket_id == ticket.id and f"#{ticket.id}" in run.question


def test_widget_ticket_opening_message_visible_in_panel_and_once_on_tracking(anon_client, db, cfg, mailer):
    """Seed kuralı: ilk müşteri metni hem tickets.body hem CUSTOMER mesajı (panel sadece mesajları gösterir).
    27 Aralık: widget talebinde mesaj yoktu, çalışan müşterinin yazdığını göremiyordu."""
    from app.models.enums import MessageKind
    known = db.scalars(select(Customer).order_by(Customer.id)).first()
    sub = WidgetSubmission(email=known.email, contact_name="Ayşe", company_name="B", subject="Konu 7c1",
                           body="İlk mesaj metni 7c1.", category="OTHER", status="UNVERIFIED", ip_hash="x")
    db.add(sub)
    db.flush()
    ticket, raw = intake.accept(db, sub, tenant_slug="defterix", customer=known)
    db.commit()
    first = [m for m in ticket.messages if m.kind == MessageKind.CUSTOMER]
    assert [m.body for m in first] == ["İlk mesaj metni 7c1."] and first[0].author == "Ayşe"
    page = anon_client.get(f"/t/defterix/{raw}").text
    assert page.count("İlk mesaj metni 7c1.") == 1


@pytest.mark.parametrize("known", [True, False])
def test_mail_goes_out_after_commit_and_its_failure_keeps_the_ticket(anon_client, db, cfg, mailer, monkeypatch, known):
    """SMTP hatası müşterinin talebini geri almamalı."""
    from app.services import auth

    class Down:
        def send(self, *a, **k):
            raise OSError("SMTP kapalı")
    monkeypatch.setattr(auth, "get_mailer", lambda: Down())
    email = db.scalars(select(Customer).order_by(Customer.id)).first().email if known else "yeni@example.com"
    before = _subs(db)
    assert _post(anon_client, cfg.public_key, _form(email, subject="Posta kapalı 5d1")).status_code == 200
    assert _subs(db) == before + 1


def test_verify_link_works_when_mail_is_down(anon_client, db, cfg, mailer, monkeypatch):
    from app.services import auth
    _post(anon_client, cfg.public_key, _form("yeni@example.com"))
    link = re.search(r"https?://[^/\s]+(/w/\S+)", mailer.sent[-1][2]).group(1)

    class Down:
        def send(self, *a, **k):
            raise OSError("SMTP kapalı")
    monkeypatch.setattr(auth, "get_mailer", lambda: Down())
    assert anon_client.get(link, follow_redirects=False).status_code == 303
