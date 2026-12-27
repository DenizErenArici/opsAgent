"""Demo giden kutusu (demo entegrasyonları Task 1): demo kiracının e-postası gönderilmez, kutuya yazılır."""
import pytest
from sqlalchemy import func, select, text

from app.models.tables import DemoOutbox
from app.services import outbox
from tests.test_intake import _submit


@pytest.fixture
def demo_kind(as_owner):
    with as_owner() as s:
        s.execute(text("UPDATE tenants SET kind = 'DEMO' WHERE id = 1"))


def test_demo_mail_goes_to_outbox_not_mailer(db, demo_kind, mailer):
    assert outbox.is_demo(db)
    outbox.send_mail(db, "a@demo.invalid", "Konu", "Gövde")
    assert mailer.sent == []
    rows = db.scalars(select(DemoOutbox)).all()
    assert [(r.kind, r.recipient, r.subject, r.body) for r in rows] == [("MAIL", "a@demo.invalid", "Konu", "Gövde")]


def test_seed_mail_uses_mailer(db, mailer):
    assert not outbox.is_demo(db)
    outbox.send_mail(db, "a@example.com", "Konu", "Gövde")
    assert len(mailer.sent) == 1
    assert db.scalars(select(DemoOutbox)).all() == []


def test_seed_invite_still_mails(client, mailer):
    r = client.post("/api/v1/team/invites", json={"email": "yeni@example.com", "role": "AGENT"})
    assert r.status_code == 200
    assert [m[0] for m in mailer.sent] == ["yeni@example.com"]


def test_demo_widget_verify_mail_in_outbox(db, demo_kind, mailer):
    _submit(db, "tanimsiz@example.org")
    assert mailer.sent == []
    assert [r.subject for r in db.scalars(select(DemoOutbox))] == ["Talebinizi doğrulayın"]


def test_outbox_isolated_between_tenants(tenant2, db, demo_kind):  # tenant2 önce: db tabloları kilitler
    from app.core.tenancy import set_tenant
    outbox.record(db, "MAIL", "a@demo.invalid", "Konu", "Gövde")
    db.flush()
    set_tenant(db, tenant2)
    assert db.scalars(select(DemoOutbox)).all() == []
    assert db.scalar(text("SELECT count(*) FROM demo_outbox")) == 0  # RLS, ORM filtresi olmadan da


def test_demo_webhook_goes_to_outbox_not_network(db, demo_kind, monkeypatch):
    """Demoda imzalı webhook ağa çıkmaz: kutuya yazılır, teslimat DELIVERED, yeniden deneme işi yok."""
    from app.models.enums import DeliveryStatus
    from app.models.tables import Job
    from app.services import webhooks
    monkeypatch.setenv("EGRESS_ALLOW_HTTP_LOCAL", "1")
    ep, _secret = webhooks.create_endpoint(db, "http://127.0.0.1:8020/hooks", ["webhook.test"])
    [d] = webhooks.emit(db, "webhook.test", {"hello": "dünya"})
    jobs_before = db.scalar(select(func.count()).select_from(Job))

    def boom(*a, **kw):
        raise AssertionError("demoda ağ çağrısı yapıldı")
    webhooks.deliver(db, {"delivery_id": str(d.id)}, post=boom)
    db.refresh(d)
    assert (d.status, d.attempts) == (DeliveryStatus.DELIVERED, 1)
    [row] = [r for r in db.scalars(select(DemoOutbox)) if r.kind == "WEBHOOK"]
    assert (row.recipient, row.subject) == (ep.url, "webhook.test")
    head, _, body = row.body.partition("\n\n")
    assert "webhook-id: " in head and "webhook-signature: v1," in head and '"hello":"dünya"' in body
    assert db.scalar(select(func.count()).select_from(Job)) == jobs_before


def test_outbox_api_newest_first_owner_only(as_role, db, demo_kind):
    """Kutuda davet bağlantıları ve kodlar var: sadece OWNER okur (kod incelemesi, 28 Aralık)."""
    from app.models.enums import Role
    ids = [outbox.record(db, "MAIL", f"k{i}@demo.invalid", f"Konu {i}", "Gövde").id for i in range(3)]
    db.commit()
    data = as_role(Role.OWNER).get("/api/v1/outbox?limit=2").json()["data"]
    assert [d["id"] for d in data] == [ids[2], ids[1]] and data[0]["kind"] == "MAIL"
    assert set(data[0]) == {"id", "kind", "recipient", "subject", "body", "created_at"}
