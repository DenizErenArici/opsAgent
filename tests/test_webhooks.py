"""Webhook giden kutusu: olay onayla aynı transaction'da yazılır, worker imzalı POST atar, hata olursa takvimle dener."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.models.enums import ActionStatus, DeliveryStatus, JobStatus, MessageKind, TicketStatus
from app.models.tables import AgentRun, Job, Ticket, WebhookDelivery, WebhookEndpoint
from app.services import actions, audit, tickets, webhooks
from app.services import customers as customers_service

NOW = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)


def _endpoint(db, events=webhooks.EVENTS, url="https://hooks.example.com/opsagent", active=True):
    ep = WebhookEndpoint(url=url, events=list(events), active=active)
    db.add(ep)
    db.flush()
    return ep


def _deliveries(db):
    return list(db.scalars(select(WebhookDelivery).order_by(WebhookDelivery.created_at)))


def _webhook_jobs(db, delivery_id):
    return list(db.scalars(select(Job).where(Job.kind == "webhook",
                                             Job.payload["delivery_id"].astext == str(delivery_id))
                           .order_by(Job.id)))


def _run(db):
    run = AgentRun(question="test", model="test")
    db.add(run)
    db.flush()
    return run.id


def _plan_action(db):
    _, old = customers_service.get_customer_with_plan(db, 1)
    target = "ENTERPRISE" if old.code != "ENTERPRISE" else "PRO"
    return actions.propose(db, _run(db), "change_customer_plan", {"customer_id": 1, "plan_code": target}, "talep")


def _draft(db, ticket_id=1):
    return tickets.add_message(db, ticket_id, kind=MessageKind.DRAFT, author="OpsAgent", body="Merhaba, iade 14 gün.")


class FakePost:
    def __init__(self, status=204, exc=None):
        self.status, self.exc, self.calls = status, exc, []

    def __call__(self, url, *, content, headers, timeout, follow_redirects):
        self.calls.append({"url": url, "content": content, "headers": headers, "timeout": timeout,
                           "follow_redirects": follow_redirects})
        if self.exc:
            raise self.exc
        return httpx.Response(self.status, text="x" * 2000 if self.status >= 500 else "")


@pytest.fixture
def public_dns(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))])


def test_emit_without_endpoints_writes_nothing(db):
    before = len(_deliveries(db))
    assert webhooks.emit(db, "reply.approved", {"x": 1}) == []
    assert len(_deliveries(db)) == before


def test_approve_action_emits_executed(db):
    _endpoint(db)
    done = actions.approve(db, _plan_action(db).id, decided_by="onay@example.com")
    assert done.status == ActionStatus.EXECUTED
    [d] = _deliveries(db)
    assert d.event == "action.executed" and d.status == DeliveryStatus.PENDING
    assert d.payload["type"] == "action.executed"
    assert d.payload["data"]["tool_name"] == "change_customer_plan"
    assert d.payload["data"]["decided_by"] == "onay@example.com"
    assert d.payload["data"]["customer_id"] == 1
    assert len(_webhook_jobs(db, d.id)) == 1


def test_failed_action_emits_nothing(db):
    _endpoint(db)
    t = tickets.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]
    action = actions.propose(db, _run(db), "update_ticket_status", {"ticket_id": t.id, "status": "IN_PROGRESS"}, "x")
    tickets.update_ticket(db, t.id, status=TicketStatus.RESOLVED)
    assert actions.approve(db, action.id, decided_by="onay@example.com").status == ActionStatus.FAILED
    assert _deliveries(db) == []


def test_rollback_drops_delivery(db):
    _endpoint(db)
    m = _draft(db)
    with pytest.raises(RuntimeError):
        with db.begin_nested():
            tickets.approve_draft(db, 1, m.id, "onay@example.com")
            raise RuntimeError("sonraki adım patladı")
    assert _deliveries(db) == []
    assert db.scalars(select(Job).where(Job.kind == "webhook")).all() == []


def test_approve_draft_emits_reply_with_customer_email(db):
    _endpoint(db)
    m = _draft(db)
    tickets.approve_draft(db, 1, m.id, "onay@example.com")
    [d] = _deliveries(db)
    data = d.payload["data"]
    t = db.get(Ticket, 1)
    assert d.event == "reply.approved"
    assert (data["ticket_id"], data["message_id"], data["approved_by"]) == (1, m.id, "onay@example.com")
    assert data["customer_email"] == t.customer.email and data["body"] == "Merhaba, iade 14 gün."


def test_unsubscribed_event_skipped(db):
    _endpoint(db, events=["reply.approved"])
    _endpoint(db, active=False)
    actions.approve(db, _plan_action(db).id, decided_by="onay@example.com")
    assert _deliveries(db) == []


def test_deliver_success(db, public_dns):
    ep = _endpoint(db)
    [d] = webhooks.emit(db, "webhook.test", {"hello": "dünya"})
    post = FakePost(204)
    webhooks.deliver(db, {"delivery_id": str(d.id)}, post=post, now=NOW)
    assert d.status == DeliveryStatus.DELIVERED and d.delivered_at == NOW and d.attempts == 1
    [call] = post.calls
    assert call["url"] == ep.url and call["follow_redirects"] is False and call["timeout"] == 10
    h = call["headers"]
    assert h["webhook-id"] == str(d.id) and h["content-type"] == "application/json"
    secret = webhooks.secret_for(ep.tenant_id, ep.id, ep.secret_version)
    assert webhooks.verify(secret, h, call["content"], now=int(NOW.timestamp()))
    assert "dünya".encode() in call["content"]


def test_deliver_retry_schedule(db, public_dns):
    _endpoint(db)
    [d] = webhooks.emit(db, "webhook.test", {})
    post = FakePost(500)
    webhooks.deliver(db, {"delivery_id": str(d.id)}, post=post, now=NOW)
    assert d.status == DeliveryStatus.PENDING and d.attempts == 1 and d.last_status_code == 500
    assert d.next_attempt_at == NOW + timedelta(seconds=60)
    jobs_ = _webhook_jobs(db, d.id)
    assert len(jobs_) == 2 and jobs_[-1].run_after == NOW + timedelta(seconds=60)
    assert jobs_[-1].status == JobStatus.QUEUED
    for i, wait in enumerate(webhooks.RETRY[1:], start=2):
        webhooks.deliver(db, {"delivery_id": str(d.id)}, post=post, now=NOW)
        assert d.attempts == i and d.next_attempt_at == NOW + timedelta(seconds=wait)
    webhooks.deliver(db, {"delivery_id": str(d.id)}, post=post, now=NOW)  # 6. deneme
    assert d.status == DeliveryStatus.FAILED and d.attempts == 6 and d.next_attempt_at is None
    assert len(_webhook_jobs(db, d.id)) == 6  # ilk iş + 5 yeniden deneme; 6. hatadan sonra yeni iş yok


def test_network_error_retries(db, public_dns):
    _endpoint(db)
    [d] = webhooks.emit(db, "webhook.test", {})
    webhooks.deliver(db, {"delivery_id": str(d.id)}, post=FakePost(exc=httpx.ConnectTimeout("zaman aşımı")), now=NOW)
    assert d.status == DeliveryStatus.PENDING and d.last_status_code is None and "zaman aşımı" in d.last_error


def test_deliver_410_disables_endpoint(db, public_dns):
    ep = _endpoint(db)
    [d] = webhooks.emit(db, "webhook.test", {})
    webhooks.deliver(db, {"delivery_id": str(d.id)}, post=FakePost(410), now=NOW)
    assert d.status == DeliveryStatus.FAILED and ep.active is False
    assert audit.history(db, "webhook", ep.id)[-1].after["active"] is False  # zil buradan okur
    assert len(_webhook_jobs(db, d.id)) == 1


def test_deliver_rechecks_url(db):
    ep = _endpoint(db)
    [d] = webhooks.emit(db, "webhook.test", {})
    ep.url = "https://10.0.0.1/hook"  # kayıtta genel görünen ad sonra iç IP'ye döndü (aynı etki)
    db.flush()
    post = FakePost(204)
    webhooks.deliver(db, {"delivery_id": str(d.id)}, post=post, now=NOW)
    assert post.calls == [] and d.status == DeliveryStatus.FAILED and "iç ağ" in d.last_error


def test_error_text_truncated(db, public_dns):
    _endpoint(db)
    [d] = webhooks.emit(db, "webhook.test", {})
    webhooks.deliver(db, {"delivery_id": str(d.id)}, post=FakePost(exc=httpx.ConnectError("e" * 2000)), now=NOW)
    assert len(d.last_error) <= 500


def test_already_delivered_is_noop(db, public_dns):
    _endpoint(db)
    [d] = webhooks.emit(db, "webhook.test", {})
    webhooks.deliver(db, {"delivery_id": str(d.id)}, post=FakePost(204), now=NOW)
    post = FakePost(204)
    webhooks.deliver(db, {"delivery_id": str(d.id)}, post=post, now=NOW)  # aynı iş iki kez alındı
    assert post.calls == [] and d.attempts == 1


def test_rebinding_at_send_fails_without_retry(db, public_dns):
    """Gönderim anında adres iç ağa döndüyse (safe_request UnsafeUrl): yeniden deneme yok, FAILED."""
    from app.core.egress import UnsafeUrl
    _endpoint(db)
    [d] = webhooks.emit(db, "webhook.test", {})
    webhooks.deliver(db, {"delivery_id": str(d.id)}, post=FakePost(exc=UnsafeUrl("Adres iç ağa çıkıyor (10.0.0.5)")), now=NOW)
    assert d.status == DeliveryStatus.FAILED and "iç ağ" in d.last_error
    assert len(_webhook_jobs(db, d.id)) == 1


def test_dns_failure_retries_not_fails(db, monkeypatch):
    """Denetim (28 Aralık): DNS'in bir an cevap vermemesi teslimatı kalıcı FAILED yapmasın; takvimle yeniden dener.
    İç ağa çıkan adres ise yine kalıcı (test_deliver_rechecks_url)."""
    import socket

    def down(*a, **k):
        raise socket.gaierror("geçici")
    _endpoint(db)
    [d] = webhooks.emit(db, "webhook.test", {})
    monkeypatch.setattr(socket, "getaddrinfo", down)
    webhooks.deliver(db, {"delivery_id": str(d.id)}, now=NOW)  # gerçek gönderim yolu; ağa çıkmadan çözmede düşer
    assert d.status == DeliveryStatus.PENDING and d.attempts == 1 and "çözülemedi" in d.last_error
    assert d.next_attempt_at == NOW + timedelta(seconds=60) and len(_webhook_jobs(db, d.id)) == 2


def test_receiver_response_body_is_not_read(monkeypatch):
    """Alıcı sonsuz cevap gönderse de sadece durum kodu okunur."""
    import socket

    from app.core import egress

    def endless():
        raise AssertionError("gövde okundu")
        yield b""
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", p))])
    monkeypatch.setattr(egress, "_client", httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=endless()))))
    r = webhooks._post("https://hooks.example.com/", content=b"{}")
    assert r.status_code == 200 and r.is_closed
