"""Webhook API (OWNER): uç ekle/değiştir/sil, sır yenile, test olayı, teslimat listesi, yeniden gönder."""
import socket
import uuid

import pytest
from sqlalchemy import select

from app.core.tenancy import set_tenant
from app.models.enums import DeliveryStatus, Role
from app.models.tables import AuditEvent, WebhookDelivery, WebhookEndpoint
from app.services import webhooks

URL = "https://hooks.example.com/opsagent"


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))])


def _create(client, url=URL, events=("action.executed", "reply.approved")):
    return client.post("/api/v1/webhooks", json={"url": url, "events": list(events)})


def test_create_shows_secret_once(client, db):
    r = _create(client)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["secret"].startswith("whsec_") and data["url"] == URL and data["active"] is True
    ep = db.get(WebhookEndpoint, data["id"])
    assert data["secret"] == webhooks.secret_for(ep.tenant_id, ep.id, 1)
    listed = client.get("/api/v1/webhooks").json()["data"]
    assert [e["id"] for e in listed] == [data["id"]] and "secret" not in listed[0]
    e = db.scalars(select(AuditEvent).where(AuditEvent.action == "webhook.created")).one()
    assert "whsec_" not in str(e.after)


def test_max_five_endpoints(client):
    for i in range(5):
        assert _create(client, url=f"{URL}/{i}").status_code == 200
    r = _create(client, url=f"{URL}/6")
    assert r.status_code == 409 and r.json()["success"] is False


@pytest.mark.parametrize("url", ["http://127.0.0.1:8020/hook", "https://10.0.0.1/x", "ftp://x.com"])
def test_unsafe_url_rejected(client, url):
    r = _create(client, url=url)
    assert r.status_code == 400 and r.json()["success"] is False


def test_unknown_event_rejected(client):
    assert _create(client, events=["ticket.deleted"]).status_code == 422
    assert _create(client, events=[]).status_code == 422


def test_patch_and_rotate(client, db):
    ep_id = _create(client).json()["data"]["id"]
    first = webhooks.secret_for(1, ep_id, 1)
    r = client.patch(f"/api/v1/webhooks/{ep_id}", json={"active": False, "events": ["reply.approved"]})
    assert r.json()["data"]["active"] is False and r.json()["data"]["events"] == ["reply.approved"]
    assert client.patch(f"/api/v1/webhooks/{ep_id}", json={"url": "https://10.0.0.1/"}).status_code == 400
    new = client.post(f"/api/v1/webhooks/{ep_id}/rotate").json()["data"]["secret"]
    assert new != first and new == webhooks.secret_for(1, ep_id, 2)


def test_test_event_and_deliveries(client, db):
    ep_id = _create(client, events=["reply.approved"]).json()["data"]["id"]  # test olayına abone olmasa da gider
    d = client.post(f"/api/v1/webhooks/{ep_id}/test").json()["data"]
    assert d["event"] == "webhook.test" and d["status"] == "PENDING"
    for _ in range(3):
        client.post(f"/api/v1/webhooks/{ep_id}/test")
    page1 = client.get(f"/api/v1/webhooks/{ep_id}/deliveries", params={"limit": 2}).json()["data"]
    page2 = client.get(f"/api/v1/webhooks/{ep_id}/deliveries",
                       params={"limit": 2, "before": page1[-1]["id"]}).json()["data"]
    ids = [x["id"] for x in page1 + page2]
    assert len(ids) == 4 and len(set(ids)) == 4 and d["id"] in ids  # testte hepsi aynı transaction: created_at eşit


def test_resend_only_failed(client, db):
    ep_id = _create(client).json()["data"]["id"]
    d_id = client.post(f"/api/v1/webhooks/{ep_id}/test").json()["data"]["id"]
    assert client.post(f"/api/v1/webhooks/deliveries/{d_id}/resend").status_code == 409  # PENDING
    d = db.get(WebhookDelivery, uuid.UUID(d_id))
    d.status, d.attempts, d.last_error = DeliveryStatus.FAILED, 6, "HTTP 500"
    db.flush()
    r = client.post(f"/api/v1/webhooks/deliveries/{d_id}/resend").json()["data"]
    assert (r["id"], r["status"], r["attempts"]) == (d_id, "PENDING", 0)


def test_delete_removes_deliveries(client, db):
    ep_id = _create(client).json()["data"]["id"]
    d_id = client.post(f"/api/v1/webhooks/{ep_id}/test").json()["data"]["id"]
    assert client.delete(f"/api/v1/webhooks/{ep_id}").status_code == 200
    db.expire_all()
    assert db.get(WebhookEndpoint, ep_id) is None and db.get(WebhookDelivery, uuid.UUID(d_id)) is None


def test_approver_forbidden(as_role):
    assert as_role(Role.APPROVER).get("/api/v1/webhooks").status_code == 403


def test_other_tenant_endpoint_is_404(client, db):
    set_tenant(db, 2)
    ep = WebhookEndpoint(url=URL, events=["reply.approved"], active=True)
    db.add(ep)
    db.flush()
    ep_id, d_id = ep.id, webhooks.send_test(db, ep.id).id
    db.commit()
    set_tenant(db, 1)
    for method, path in [("PATCH", f"/api/v1/webhooks/{ep_id}"), ("DELETE", f"/api/v1/webhooks/{ep_id}"),
                         ("POST", f"/api/v1/webhooks/{ep_id}/rotate"), ("POST", f"/api/v1/webhooks/{ep_id}/test"),
                         ("GET", f"/api/v1/webhooks/{ep_id}/deliveries"),
                         ("POST", f"/api/v1/webhooks/deliveries/{d_id}/resend")]:
        assert client.request(method, path, json={"active": False}).status_code == 404, path
    assert client.get("/api/v1/webhooks").json()["data"] == []
