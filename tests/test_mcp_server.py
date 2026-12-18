"""Faz C MCP sunucusu: okuma araçları dışa açılır, yazma yok, PII maskeli çıkar."""
import asyncio

import pytest
from mcp import Client

from app import mcp_server
from app.agent.masking import TOKEN, Masker
from app.models.tables import Ticket


@pytest.fixture
def masker():
    return Masker()


@pytest.fixture
def server(db, masker, monkeypatch):
    # Sunucu her çağrıda kendi oturumunu açar; testte rollback'li test oturumunu kullansın.
    monkeypatch.setattr(mcp_server, "open_session", lambda tenant_id: db)
    monkeypatch.setattr(mcp_server, "close_session", lambda s: None)
    return mcp_server.build_server(masker, 1)


def run(server, fn):
    async def go():
        async with Client(server) as c:
            return await fn(c)
    return asyncio.run(go())


def test_only_read_tools_are_listed(server):
    tools = run(server, lambda c: c.list_tools()).tools
    names = {t.name for t in tools}
    assert names == {"search_tickets", "get_ticket", "get_customer_plan", "list_plans", "search_docs"}
    assert all(t.annotations.read_only_hint for t in tools)


def test_write_tool_call_is_refused(server):
    res = run(server, lambda c: c.call_tool("draft_reply", {"ticket_id": 1, "body": "x"}))
    assert res.is_error


def test_pii_in_output_is_masked(server, db):
    t = next(t for t in db.query(Ticket).order_by(Ticket.id) if Masker().mask(t.body) != t.body)
    text = run(server, lambda c: c.call_tool("get_ticket", {"ticket_id": t.id})).content[0].text
    assert Masker().mask(text) == text  # çıktıda maskelenecek değer kalmamış
    assert TOKEN.search(text)


def test_known_token_in_args_is_unmasked(server, masker):
    tok = masker.mask("0532 123 45 67")  # dış model bu etiketi daha önce görmüş
    res = run(server, lambda c: c.call_tool("search_tickets", {"q": tok}))
    assert not res.is_error  # bilinmeyen etiket olsaydı araç reddederdi


def test_unknown_token_is_rejected(server):
    res = run(server, lambda c: c.call_tool("search_tickets", {"q": "[TEL_9]"}))
    assert res.is_error and "Çözülemeyen etiket" in res.content[0].text


def test_validation_error_is_tool_error(server):
    res = run(server, lambda c: c.call_tool("get_ticket", {"ticket_id": "abc"}))
    assert res.is_error and "Geçersiz argüman" in res.content[0].text


def test_mcp_requires_tenant(postgres, monkeypatch):
    from app.core import config

    monkeypatch.setattr(config, "MCP_TENANT", "")
    with pytest.raises(RuntimeError, match="MCP_TENANT"):
        mcp_server.resolve_tenant()
    monkeypatch.setattr(config, "MCP_TENANT", "rezervix")
    assert mcp_server.resolve_tenant() == 2
