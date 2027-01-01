"""Dış MCP araçları ajanda: build_tools'a eklenme, güvenlik katmanı, anahtarsız modda PII kapısı, run kaydı."""
import socket
from contextlib import asynccontextmanager

import pytest
from mcp.client._memory import InMemoryTransport
from mcp.client.session import ClientSession
from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations
from sqlalchemy import select

from app.agent import mcp_client
from app.agent.adapters.base import ModelReply, ToolCall
from app.agent.tools import build_tools
from app.models.tables import AgentStep
from app.services import agent_runs
from app.services import mcp_servers as svc

URL = "https://billing.example.com/mcp"
CALLS = []


def build_server() -> MCPServer:
    app = MCPServer("billing")

    @app.tool(annotations=ToolAnnotations(read_only_hint=True))
    def get_payments(customer_id: int) -> str:
        """Müşterinin son ödemeleri."""
        CALLS.append(customer_id)
        return f"Müşteri {customer_id}: 2026-11-03 449,00 TL ÖDENDİ"

    @app.tool(annotations=ToolAnnotations(read_only_hint=True))
    def lookup(phone: str) -> str:
        """Telefonla kayıt bul."""
        CALLS.append(phone)
        return "bulundu"

    return app


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))])
    app = build_server()

    @asynccontextmanager
    async def _mem(ep):
        async with InMemoryTransport(app) as (read, write), ClientSession(read, write) as s:
            await s.initialize()
            yield s

    monkeypatch.setattr(mcp_client, "_open", _mem)
    CALLS.clear()


def connect(db, auth="token", tools=("get_payments", "lookup"), name="odeme"):
    srv, _ = svc.create_server(db, name, URL, auth)
    svc.refresh_tools(db, srv.id)
    svc.set_enabled_tools(db, srv.id, list(tools))
    return srv


def test_enabled_external_tools_join_build_tools(db):
    connect(db, tools=("get_payments",))
    tools = build_tools(db)
    assert "odeme__get_payments" in tools and "odeme__lookup" not in tools
    t = tools["odeme__get_payments"]
    assert t["description"].startswith("[Dış sistem: odeme] ")
    assert t["parameters"]["properties"]["customer_id"]["type"] == "integer"


def test_call_goes_to_server_and_output_is_marked_untrusted(db):
    connect(db)
    out = build_tools(db)["odeme__get_payments"]["fn"](customer_id=7)
    assert CALLS == [7]
    assert out["content"].startswith("<<veri:mcp:odeme:") and "449,00 TL" in out["content"]


def test_schema_violation_rejected_before_call(db):
    connect(db)
    out = build_tools(db)["odeme__get_payments"]["fn"](customer_id="yedi")
    assert out["error"].startswith("Geçersiz argüman") and CALLS == []


def test_no_auth_server_never_receives_personal_data(db):
    connect(db, auth="none")
    out = build_tools(db)["odeme__lookup"]["fn"](phone="0532 123 45 67")
    assert out == {"error": "Dış sunucuya kişisel veri gönderilmez."} and CALLS == []


def test_token_server_may_receive_personal_data(db):
    connect(db, auth="token")
    out = build_tools(db)["odeme__lookup"]["fn"](phone="0532 123 45 67")
    assert "bulundu" in out["content"] and CALLS == ["0532 123 45 67"]


def test_server_down_is_error_not_crash(db, monkeypatch):
    connect(db)

    @asynccontextmanager
    async def _down(ep):
        raise OSError("bağlantı reddedildi")
        yield  # pragma: no cover

    monkeypatch.setattr(mcp_client, "_open", _down)
    out = build_tools(db)["odeme__get_payments"]["fn"](customer_id=7)
    assert "error" in out


def test_failed_call_records_last_error_on_server(db, monkeypatch):
    # Spec: çağrı hatası run'ı düşürmez ama sunucunun last_error'ı güncellenir (panel bunu gösterir).
    srv = connect(db)

    @asynccontextmanager
    async def _down(ep):
        raise OSError("bağlantı reddedildi")
        yield  # pragma: no cover

    monkeypatch.setattr(mcp_client, "_open", _down)
    out = build_tools(db)["odeme__get_payments"]["fn"](customer_id=7)
    db.refresh(srv)
    assert srv.last_error and srv.last_error in out["error"] and "mcpt_" not in srv.last_error


def test_tool_removed_on_server_but_still_cached_is_error(db):
    srv = connect(db)
    srv.tools = [*srv.tools, {"name": "gone", "description": "", "read_only": True,
                              "input_schema": {"type": "object", "properties": {}}}]
    srv.enabled_tools = [*srv.enabled_tools, "gone"]
    db.flush()
    out = build_tools(db)["odeme__gone"]["fn"]()
    assert out.get("error") or out.get("is_error")


def test_bad_schema_skipped_and_long_description_cut(db):
    srv = connect(db)
    srv.tools = [{"name": "get_payments", "description": "x" * 10_000, "read_only": True,
                  "input_schema": {"type": "object", "properties": {"customer_id": {"type": "integer"}}}},
                 {"name": "lookup", "description": "d", "read_only": None, "input_schema": "bozuk"}]
    db.flush()
    tools = build_tools(db)
    assert "odeme__lookup" not in tools
    assert len(tools["odeme__get_payments"]["description"]) <= 500 + len("[Dış sistem: odeme] ")


def test_inactive_server_tools_not_offered(db):
    srv = connect(db)
    svc.update_server(db, srv.id, active=False)
    assert not any("__" in n for n in build_tools(db))


class OneCall:
    model = "scripted"

    def __init__(self):
        self.turn = 0

    def generate(self, messages, tools):
        self.turn += 1
        if self.turn == 1:
            return ModelReply(tool_calls=[ToolCall("odeme__get_payments", {"customer_id": 7})])
        return ModelReply(text="Son ödemeniz 449,00 TL, 3 Kasım'da alındı.")


def test_run_records_external_tool_step(db):
    connect(db)
    run = agent_runs.start_run(db, "Müşteri 7'nin son ödemesi ne?", OneCall())
    step = db.scalars(select(AgentStep).where(AgentStep.run_id == run.id,
                                              AgentStep.tool_name == "odeme__get_payments")).one()
    assert "449,00 TL" in str(step.output)
