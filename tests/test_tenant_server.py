"""Örnek kiracı sunucusu: OpsAgent'ın imzasını doğrular, tekrar gelen id'yi bir kez kaydeder."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.services.webhooks import sign
from app.services.webhooks import verify as our_verify
from examples.tenant_server import app as server

# Gerçek sır değil: Standard Webhooks ve Svix kütüphanelerinin herkese açık test vektörü
# (libraries/python/tests/test_webhooks.py). Hiçbir hesaba bağlı değil; imza hesabını doğrulamak için.
SECRET = "whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw"


@pytest.fixture
def c(monkeypatch):
    monkeypatch.setenv("TENANT_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("TENANT_FAIL_RATE", "0")
    server.EVENTS.clear()
    server.SEEN.clear()
    return TestClient(server.app)


def _send(c, msg_id="msg_1", ts=None, body=None, sig=None):
    body = body or json.dumps({"type": "reply.approved", "data": {"body": "<b>merhaba</b>"}}).encode()
    ts = ts or int(time.time())
    headers = {"webhook-id": msg_id, "webhook-timestamp": str(ts),
               "webhook-signature": sig or sign(SECRET, msg_id, ts, body), "content-type": "application/json"}
    return c.post("/hook", content=body, headers=headers)


def test_valid_signature_recorded_and_escaped(c):
    assert _send(c).status_code == 200
    page = c.get("/").text
    assert "reply.approved" in page and "<b>merhaba</b>" not in page and "&lt;b&gt;" in page


def test_bad_signature_401(c):
    assert _send(c, sig="v1,AAAA").status_code == 401 and not server.EVENTS


def test_old_timestamp_401(c):
    assert _send(c, ts=int(time.time()) - 360).status_code == 401


def test_duplicate_id_recorded_once(c):
    assert _send(c).status_code == 200 and _send(c).status_code == 200
    assert len(server.EVENTS) == 1


def test_copy_matches_service_verify():
    body, ts = b'{"a":1}', 1700000000
    h = {"webhook-id": "x", "webhook-timestamp": str(ts), "webhook-signature": sign(SECRET, "x", ts, body)}
    for b in (body, b'{"a":2}'):
        assert server.verify(SECRET, h, b, now=ts) == our_verify(SECRET, h, b, now=ts)
