"""MCP istemcisi: bellek içi sunucuyla araç listesi/çağrı; IP sabitlemeli taşıma (ağ yok)."""
import asyncio
import socket
from contextlib import asynccontextmanager

import anyio
import httpx2
import pytest
from mcp.client._memory import InMemoryTransport
from mcp.client.session import ClientSession
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from app.agent import mcp_client
from app.agent.mcp_client import Endpoint, McpUnavailable, PinnedTransport, call_tool, list_tools
from app.core.egress import UnsafeUrl


def fake_resolve(*ips):
    def resolve(host, port, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]
    return resolve


def build_server() -> MCPServer:
    app = MCPServer("test")

    @app.tool(annotations=ToolAnnotations(read_only_hint=True))
    def get_payments(customer_id: int) -> str:
        """Son ödemeler."""
        return f"ödemeler {customer_id}"

    @app.tool()
    def big() -> str:
        """Uzun çıktı."""
        return "x" * 5000

    @app.tool()
    def boom() -> str:
        """Hata."""
        raise ToolError("fatura sistemi kapalı")

    @app.tool()
    async def slow() -> str:
        """Yavaş."""
        await asyncio.sleep(1)
        return "geç"

    return app


@pytest.fixture
def server(monkeypatch):
    app = build_server()

    @asynccontextmanager
    async def _mem(ep):
        async with InMemoryTransport(app) as (read, write), ClientSession(read, write) as s:
            await s.initialize()
            yield s

    monkeypatch.setattr(mcp_client, "_open", _mem)
    return app


EP = Endpoint("https://billing.example.com/mcp", token="mcpt_gizli")


def test_list_tools_returns_name_schema_and_read_only(server):
    tools = {t["name"]: t for t in list_tools(EP)}
    assert set(tools) == {"get_payments", "big", "boom", "slow"}
    assert tools["get_payments"]["read_only"] is True
    assert tools["big"]["read_only"] is None
    assert tools["get_payments"]["input_schema"]["properties"]["customer_id"]["type"] == "integer"
    assert tools["get_payments"]["description"] == "Son ödemeler."


def test_call_tool_returns_text(server):
    assert call_tool(EP, "get_payments", {"customer_id": 5}) == {"content": "ödemeler 5", "truncated": False}


def test_call_tool_truncates_long_output(server):
    out = call_tool(EP, "big", {})
    assert len(out["content"]) == 4000 and out["truncated"] is True


def test_tool_error_is_content_flagged_not_our_error(server):
    # Sunucunun döndürdüğü hata metni de dış veridir: işaretlenebilsin diye content'te, is_error ile.
    out = call_tool(EP, "boom", {})
    assert out["is_error"] is True and "fatura sistemi kapalı" in out["content"]
    assert "error" not in out


def test_timeout_is_error_not_exception(server):
    out = call_tool(EP, "slow", {}, timeout=0.2)
    assert "error" in out and "zaman" in out["error"].lower()
    with pytest.raises(McpUnavailable):
        list_tools(EP, timeout=0.0001)


def test_connection_error_never_leaks_token(monkeypatch):
    @asynccontextmanager
    async def _broken(ep):
        raise httpx2.ConnectError(f"bağlanamadı {ep.url}")
        yield  # pragma: no cover

    monkeypatch.setattr(mcp_client, "_open", _broken)
    out = call_tool(EP, "get_payments", {"customer_id": 1})
    assert "error" in out and "mcpt_gizli" not in out["error"]
    with pytest.raises(McpUnavailable) as e:
        list_tools(EP)
    assert "mcpt_gizli" not in e.value.message


def _send(transport, url):
    async def go():
        async with httpx2.AsyncClient(transport=transport, follow_redirects=False) as c:
            return await c.get(url)
    return anyio.run(go)


def test_pinned_transport_connects_to_checked_ip_with_name_as_host_and_sni():
    seen = []
    inner = httpx2.MockTransport(lambda r: seen.append(r) or httpx2.Response(200))
    _send(PinnedTransport(inner, resolve=fake_resolve("93.184.216.34")), "https://billing.example.com/mcp")
    (req,) = seen
    assert req.url.host == "93.184.216.34"
    assert req.headers["host"] == "billing.example.com"
    assert req.extensions["sni_hostname"] == "billing.example.com"


def test_pinned_transport_does_not_follow_redirect_to_internal_ip():
    seen = []
    inner = httpx2.MockTransport(
        lambda r: seen.append(r) or httpx2.Response(302, headers={"location": "http://10.0.0.5/"}))
    r = _send(PinnedTransport(inner, resolve=fake_resolve("93.184.216.34")), "https://billing.example.com/mcp")
    assert r.status_code == 302 and len(seen) == 1


def test_pinned_transport_rejects_internal_ip_before_sending():
    seen = []
    inner = httpx2.MockTransport(lambda r: seen.append(r) or httpx2.Response(200))
    with pytest.raises(UnsafeUrl):
        _send(PinnedTransport(inner, resolve=fake_resolve("10.0.0.5")), "https://billing.example.com/mcp")
    assert seen == []


def test_pinned_transport_local_http_only_with_flag(monkeypatch):
    inner = httpx2.MockTransport(lambda r: httpx2.Response(200))
    monkeypatch.delenv("EGRESS_ALLOW_HTTP_LOCAL", raising=False)
    monkeypatch.delenv("WEBHOOK_ALLOW_HTTP_LOCAL", raising=False)
    with pytest.raises(UnsafeUrl):
        _send(PinnedTransport(inner), "http://127.0.0.1:8050/mcp")
    monkeypatch.setenv("EGRESS_ALLOW_HTTP_LOCAL", "1")
    assert _send(PinnedTransport(inner), "http://127.0.0.1:8050/mcp").status_code == 200


def test_server_rejection_has_readable_reason(monkeypatch):
    from mcp.shared.exceptions import MCPError

    @asynccontextmanager
    async def _rejected(ep):
        raise MCPError(-32603, "Server returned an error response")  # SDK'nın 401 cevabındaki hali
        yield  # pragma: no cover

    monkeypatch.setattr(mcp_client, "_open", _rejected)
    with pytest.raises(McpUnavailable, match="token ya da adres"):
        list_tools(EP)


# ---------- Onaylı yazma (Aşama 11) ----------

def test_write_reports_done_and_passes_key_outside_arguments(server):
    from mcp.server.mcpserver import Context
    seen = {}

    @server.tool()
    def pay(amount: str, ctx: Context) -> str:
        seen.update(ctx.request_context.meta or {})
        return f"ok {amount}"

    assert mcp_client.send_write(EP, "pay", {"amount": "5"}, key="k-1") == ("done", "ok 5")
    assert seen["idempotencyKey"] == "k-1"


def test_write_explicit_error_is_refused(server):
    outcome, text = mcp_client.send_write(EP, "boom", {}, key="k")
    assert outcome == "refused" and "fatura sistemi kapalı" in text


def test_write_timeout_after_start_is_unknown(server):
    assert mcp_client.send_write(EP, "slow", {}, key="k", timeout=0.3)[0] == "unknown"


def test_write_connection_error_is_not_sent(monkeypatch):
    @asynccontextmanager
    async def _broken(ep):
        raise httpx2.ConnectError("yok")
        yield  # pragma: no cover
    monkeypatch.setattr(mcp_client, "_open", _broken)
    assert mcp_client.send_write(EP, "pay", {}, key="k")[0] == "not_sent"


def test_write_answer_survives_a_failing_disconnect(server, monkeypatch):
    # Cevap geldiyse kapanıştaki hata sonucu "belirsiz" yapmaz.
    opened = mcp_client._open

    @asynccontextmanager
    async def _bad_close(ep):
        async with opened(ep) as s:
            yield s
        raise httpx2.ReadError("kapanış")
    monkeypatch.setattr(mcp_client, "_open", _bad_close)
    assert mcp_client.send_write(EP, "get_payments", {"customer_id": 5}, key="k") == ("done", "ödemeler 5")


async def _endless():
    while True:
        yield b"x" * 100_000


@pytest.mark.parametrize("response", [
    lambda: httpx2.Response(200, content=_endless()),
    lambda: httpx2.Response(200, headers={"content-encoding": "gzip"}, content=__import__("gzip").compress(b"x"))])
def test_huge_or_compressed_answer_is_refused(response):
    seen = []
    inner = httpx2.MockTransport(lambda r: seen.append(r.headers["accept-encoding"]) or response())
    with pytest.raises(UnsafeUrl):
        _send(PinnedTransport(inner, resolve=fake_resolve("93.184.216.34")), "https://billing.example.com/mcp")
    assert seen == ["identity"]
