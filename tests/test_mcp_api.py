"""MCP sunucu API'si (OWNER): token bir kez, araç getir (hata → 502 + last_error kalır), araç izinleri."""
import socket

import pytest
from sqlalchemy import select

from app.agent import mcp_client
from app.agent.mcp_client import McpUnavailable
from app.models.enums import Role
from app.models.tables import McpServer

URL = "https://billing.example.com/mcp"
TOOLS = [{"name": "get_payments", "description": "Ödemeler", "read_only": True,
          "input_schema": {"type": "object", "properties": {"customer_id": {"type": "integer"}}}},
         {"name": "cancel", "description": "İptal", "read_only": None, "input_schema": {"type": "object"}}]


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))])
    monkeypatch.setattr(mcp_client, "list_tools", lambda ep, timeout=10: TOOLS)


def _create(client, auth="token"):
    return client.post("/api/v1/mcp-servers", json={"label": "odeme", "url": URL, "auth": auth})


def test_create_shows_token_once(client):
    r = _create(client)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["token"].startswith("mcpt_") and data["auth"] == "token" and data["tools"] == []
    listed = client.get("/api/v1/mcp-servers").json()["data"]
    assert [x["id"] for x in listed] == [data["id"]] and "token" not in listed[0]


def test_refresh_lists_tools_with_agent_names(client, monkeypatch):
    sid = _create(client, "none").json()["data"]["id"]
    r = client.post(f"/api/v1/mcp-servers/{sid}/refresh")
    assert r.status_code == 200, r.text
    tools = {t["name"]: t for t in r.json()["data"]["tools"]}
    assert tools["get_payments"]["agent_name"] == "odeme__get_payments" and tools["cancel"]["read_only"] is None


def test_refresh_failure_is_502_and_error_is_kept(client, db, monkeypatch):
    def broken(ep, timeout=10):
        raise McpUnavailable("MCP sunucusuna ulaşılamadı (ConnectError).")

    monkeypatch.setattr(mcp_client, "list_tools", broken)
    sid = _create(client).json()["data"]["id"]
    r = client.post(f"/api/v1/mcp-servers/{sid}/refresh")
    assert r.status_code == 502 and r.json()["success"] is False
    db.expire_all()
    assert "ulaşılamadı" in db.get(McpServer, sid).last_error  # istek commit oldu, hata panelde görünür


def test_enable_tools_and_limit(client, monkeypatch):
    sid = _create(client).json()["data"]["id"]
    client.post(f"/api/v1/mcp-servers/{sid}/refresh")
    r = client.put(f"/api/v1/mcp-servers/{sid}/tools", json={"names": ["get_payments"]})
    assert r.status_code == 200 and r.json()["data"]["enabled_tools"] == ["get_payments"]
    assert client.put(f"/api/v1/mcp-servers/{sid}/tools", json={"names": ["yok"]}).status_code == 422
    assert client.put(f"/api/v1/mcp-servers/{sid}/tools", json={"names": [f"t{i}" for i in range(9)]}).status_code == 422


def test_rotate_and_delete(client, db):
    sid = _create(client).json()["data"]["id"]
    assert client.post(f"/api/v1/mcp-servers/{sid}/rotate").json()["data"]["token"].startswith("mcpt_")
    assert client.delete(f"/api/v1/mcp-servers/{sid}").status_code == 200
    assert db.scalars(select(McpServer)).all() == []


def test_only_owner(as_role):
    for role in (Role.APPROVER, Role.AGENT, Role.VIEWER):
        assert as_role(role).get("/api/v1/mcp-servers").status_code == 403


def test_other_tenant_server_is_404_like_missing(tenant2, client, db):  # tenant2 önce: db transaction açıkken eklerse kilit bekler
    # Başka kiracının sunucusu için cevap, var olmayan id ile birebir aynı: 403 kaydın varlığını sızdırırdı.
    from app.core.tenancy import set_tenant
    from app.services import mcp_servers as svc

    set_tenant(db, tenant2)
    other, _ = svc.create_server(db, "odeme", URL, "token")
    other_id = other.id
    db.commit()
    set_tenant(db, 1)
    missing = 999_999_999
    for method, path, body in [("PATCH", "/api/v1/mcp-servers/{}", {"active": False}),
                               ("DELETE", "/api/v1/mcp-servers/{}", None),
                               ("POST", "/api/v1/mcp-servers/{}/rotate", None),
                               ("POST", "/api/v1/mcp-servers/{}/refresh", None),
                               ("PUT", "/api/v1/mcp-servers/{}/tools", {"names": []})]:
        a = client.request(method, path.format(other_id), json=body)
        b = client.request(method, path.format(missing), json=body)
        assert a.status_code == b.status_code == 404, path
        assert a.text.replace(str(other_id), "<id>") == b.text.replace(str(missing), "<id>"), path
    assert client.get("/api/v1/mcp-servers").json()["data"] == []
    set_tenant(db, tenant2)
    assert db.get(McpServer, other_id).active  # PATCH uygulanmadı


def test_label_shown_and_run_trace_names_external_tools(client, db):
    r = client.post("/api/v1/mcp-servers", json={"label": "Ödeme sistemi", "url": URL, "auth": "none"})
    data = r.json()["data"]
    assert (data["label"], data["name"]) == ("Ödeme sistemi", "odeme_sistemi")
    client.post(f"/api/v1/mcp-servers/{data['id']}/refresh")
    assert client.patch(f"/api/v1/mcp-servers/{data['id']}", json={"label": "Fatura"}).json()["data"]["label"] == "Fatura"

    from app.models.enums import StepType
    from app.models.tables import AgentRun, AgentStep
    run = AgentRun(question="ödeme?", model="test")
    db.add(run)
    db.flush()
    db.add(AgentStep(run_id=run.id, step_no=1, type=StepType.TOOL_CALL, tool_name="odeme_sistemi__get_payments",
                     input={}, output={"content": "x"}))
    db.commit()
    run_data = client.get(f"/api/v1/agent/runs/{run.id}").json()["data"]
    assert run_data["external_tools"] == {"odeme_sistemi__get_payments": {
        "server": "Fatura", "tool": "get_payments", "description": "Ödemeler"}}
