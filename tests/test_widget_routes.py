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
    assert "frame-ancestors https://ornek.com;" in csp and "'none'" not in csp
    assert "x-frame-options" not in r.headers
    assert 'name="website"' in r.text and 'name="stamp"' in r.text
    assert "<script>" not in r.text and " style=" not in r.text  # CSP: satır içi yok


def test_form_page_without_origins_denies_framing(anon_client, db, cfg):
    widget.update_config(db, allowed_origins=[])
    db.commit()
    r = anon_client.get(f"/w/{cfg.public_key}")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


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
