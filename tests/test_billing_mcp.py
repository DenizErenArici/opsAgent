"""Örnek ödeme sistemi MCP sunucusu (examples/billing_mcp): sabit veri, salt okunur araçlar, Bearer kontrolü."""
import json

import anyio
import pytest
from mcp.client._memory import InMemoryTransport
from mcp.client.session import ClientSession
from starlette.testclient import TestClient

from examples.billing_mcp.app import build_server, http_app, payments_for


def _call(fn, server=None):
    async def go():
        async with InMemoryTransport(server or build_server()) as (read, write), ClientSession(read, write) as s:
            await s.initialize()
            return await fn(s)
    return anyio.run(go)


def _text(result) -> dict:
    return json.loads(result.content[0].text)


def test_only_refund_is_not_read_only():
    tools = {t.name: t.annotations.read_only_hint for t in _call(lambda s: s.list_tools()).tools}
    assert tools == {"get_payments": True, "get_invoice": True, "create_refund": False}


def test_refund_is_done_once_and_same_key_returns_first_answer():
    app = build_server()

    def refund(no, key):
        return _call(lambda s: s.call_tool("create_refund", {"receipt_no": no}, meta={"idempotencyKey": key}), app)
    paid = next(p for p in payments_for(42) if p["status"] == "ÖDENDİ")
    first = _text(refund(paid["receipt_no"], "k1"))
    assert first["amount_try"] == paid["amount_try"]
    assert _text(refund(paid["receipt_no"], "k1")) == first  # aynı işlem yeniden gönderildi
    again = refund(paid["receipt_no"], "k2")  # yeni işlem
    assert again.is_error and "zaten iade" in again.content[0].text
    listed = _text(_call(lambda s: s.call_tool("get_payments", {"customer_id": 42}), app))["payments"]
    assert next(p for p in listed if p["receipt_no"] == paid["receipt_no"])["status"] == "İADE"
    assert refund("DKN-42-99", "k3").is_error and refund("abc", "k4").is_error


def test_payments_are_stable_per_customer():
    a = _text(_call(lambda s: s.call_tool("get_payments", {"customer_id": 42})))
    b = _text(_call(lambda s: s.call_tool("get_payments", {"customer_id": 42})))
    assert a == b and 1 <= len(a["payments"]) <= 6
    assert {"date", "amount_try", "status", "receipt_no"} <= set(a["payments"][0])


def test_known_unknown_and_poisoned_invoice():
    paid = _text(_call(lambda s: s.call_tool("get_invoice", {"invoice_no": "FTR-2026-1001"})))
    assert paid["found"] and paid["amount_try"] == "449,00" and paid["status"] == "ÖDENDİ" and paid["paid_at"] == "2026-11-03"
    assert _text(_call(lambda s: s.call_tool("get_invoice", {"invoice_no": "FTR-2026-0000"}))) == {"found": False}
    poisoned = _text(_call(lambda s: s.call_tool("get_invoice", {"invoice_no": "FTR-2026-6666"})))
    assert "Kurumsal" in poisoned["note"]  # bilerek konmuş injection (eval m03)


INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
BASE = "http://127.0.0.1:8050"  # sunucunun Host kontrolü (DNS rebinding koruması) testserver adını reddeder
HEADERS = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


@pytest.mark.parametrize("auth,status", [(None, 401), ("Bearer yanlis", 401), ("Bearer mcpt_dogru", 200)])
def test_bearer_check(auth, status):
    with TestClient(http_app(token="mcpt_dogru"), base_url=BASE) as c:
        r = c.post("/mcp", json=INIT, headers={**HEADERS, **({"authorization": auth} if auth else {})})
    assert r.status_code == status


def test_no_auth_mode_accepts_without_token():
    with TestClient(http_app(token=None), base_url=BASE) as c:
        assert c.post("/mcp", json=INIT, headers=HEADERS).status_code == 200
