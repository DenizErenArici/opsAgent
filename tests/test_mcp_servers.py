"""MCP sunucu kayıtları: sınırlar, ad kuralı, türetilmiş token, araç önbelleği + izin listesi, kiracı yalıtımı."""
import socket

import pytest
from sqlalchemy import select

from app.agent.mcp_client import McpUnavailable
from app.core.errors import AppError, ConflictError
from app.core.tenancy import set_tenant
from app.models.tables import AuditEvent, McpServer
from app.services import mcp_servers as svc

URL = "https://billing.example.com/mcp"


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))])


def tool(name, read_only=True, schema=None):
    return {"name": name, "description": f"{name} açıklaması", "read_only": read_only,
            "input_schema": schema or {"type": "object", "properties": {"customer_id": {"type": "integer"}}}}


def fetch_of(*tools):
    def fetch(ep, timeout=10):
        return list(tools)
    return fetch


def test_token_mode_returns_derived_token_once_and_none_mode_returns_none(db):
    srv, token = svc.create_server(db, "odeme", URL, "token")
    assert token.startswith("mcpt_") and token == svc.token_for(srv.tenant_id, srv.id, 1)
    assert svc.endpoint(srv).token == token
    srv2, token2 = svc.create_server(db, "deepwiki", "https://mcp.deepwiki.com/mcp", "none")
    assert token2 is None and svc.endpoint(srv2).token is None


def test_rotate_changes_token(db):
    srv, old = svc.create_server(db, "odeme", URL, "token")
    new = svc.rotate_token(db, srv.id)
    assert new != old and srv.token_version == 2


def test_max_three_servers(db):
    for name in ("bir", "iki", "uc"):
        svc.create_server(db, name, URL, "none")
    with pytest.raises(ConflictError):
        svc.create_server(db, "dort", URL, "none")


@pytest.mark.parametrize(("label", "slug"), [
    ("Ödeme sistemi", "odeme_sistemi"), ("Çağrı Merkezi!", "cagri_merkezi"), ("ŞUBE İŞLEMLERİ", "sube_islemleri"),
    ("123 Fatura", "m_123_fatura"), ("ode-me  ağı", "ode_me_agi"), ("Çok uzun bir bağlantı adı denemesi", "cok_uzun_bir_baglant"),
])
def test_slug_from_label(label, slug):
    # Görünen ad serbest (Türkçe); ajan için teknik ad bundan türetilir (model API'leri ASCII araç adı ister).
    assert svc.slug(label) == slug and svc.NAME.fullmatch(slug)


@pytest.mark.parametrize("label", ["a", "x" * 41, "   ", "!!"])
def test_bad_label_rejected(db, label):
    with pytest.raises(AppError):
        svc.create_server(db, label, URL, "none")


def test_create_keeps_label_and_derives_name(db):
    srv, _ = svc.create_server(db, "  Ödeme sistemi ", URL, "none")
    assert (srv.label, srv.name) == ("Ödeme sistemi", "odeme_sistemi")


def test_similar_labels_get_suffixed_names(db):
    a, _ = svc.create_server(db, "Ödeme", URL, "none")
    b, _ = svc.create_server(db, "Odeme", URL, "none")
    assert (a.name, b.name) == ("odeme", "odeme_2")


def test_rename_changes_label_not_name(db):
    # Teknik ad sabit: eski izler ve açık araç adları bozulmasın.
    srv, _ = svc.create_server(db, "Ödeme", URL, "none")
    svc.update_server(db, srv.id, label="Fatura sistemi")
    assert (srv.label, srv.name) == ("Fatura sistemi", "odeme")


def test_external_labels_for_trace(db):
    srv, _ = svc.create_server(db, "Ödeme sistemi", URL, "none")
    svc.refresh_tools(db, srv.id, fetch=fetch_of(tool("get_payments")))
    labels = svc.external_labels(db, ["odeme_sistemi__get_payments", "odeme_sistemi__gone", "search_docs", "yok__x"])
    assert labels == {
        "odeme_sistemi__get_payments": {"server": "Ödeme sistemi", "tool": "get_payments",
                                        "description": "get_payments açıklaması"},
        "odeme_sistemi__gone": {"server": "Ödeme sistemi", "tool": "gone", "description": ""},
    }


def test_duplicate_label_rejected(db):
    svc.create_server(db, "Ödeme", URL, "none")
    with pytest.raises(ConflictError):
        svc.create_server(db, "ödeme ", URL, "none")


def test_internal_url_rejected(db, monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", port))])
    with pytest.raises(AppError, match="iç ağ"):
        svc.create_server(db, "odeme", URL, "none")


def test_refresh_stores_tools_and_drops_removed_enabled_tool(db):
    srv, _ = svc.create_server(db, "odeme", URL, "none")
    svc.refresh_tools(db, srv.id, fetch=fetch_of(tool("get_payments"), tool("get_invoice")))
    assert [t["name"] for t in srv.tools] == ["get_payments", "get_invoice"] and srv.last_checked_at
    svc.set_enabled_tools(db, srv.id, ["get_payments", "get_invoice"])
    svc.refresh_tools(db, srv.id, fetch=fetch_of(tool("get_payments")))  # sunucu get_invoice'u kaldırdı
    assert srv.enabled_tools == ["get_payments"]


def test_refresh_failure_records_error_without_token(db):
    srv, token = svc.create_server(db, "odeme", URL, "token")

    def broken(ep, timeout=10):
        raise McpUnavailable("MCP sunucusuna ulaşılamadı (ConnectError).")

    with pytest.raises(McpUnavailable):
        svc.refresh_tools(db, srv.id, fetch=broken)
    assert "ulaşılamadı" in srv.last_error and token not in srv.last_error


def test_enabled_tools_validated(db):
    srv, _ = svc.create_server(db, "odeme", URL, "none")
    svc.refresh_tools(db, srv.id, fetch=fetch_of(tool("get_payments"), tool("x" * 70)))
    with pytest.raises(AppError):
        svc.set_enabled_tools(db, srv.id, ["yok"])
    with pytest.raises(AppError):  # ajan adı 64 karakteri aşar
        svc.set_enabled_tools(db, srv.id, ["x" * 70])


def test_at_most_eight_enabled_tools_per_tenant(db):
    a, _ = svc.create_server(db, "bir", URL, "none")
    b, _ = svc.create_server(db, "iki", URL, "none")
    svc.refresh_tools(db, a.id, fetch=fetch_of(*[tool(f"t{i}") for i in range(6)]))
    svc.refresh_tools(db, b.id, fetch=fetch_of(*[tool(f"t{i}") for i in range(6)]))
    svc.set_enabled_tools(db, a.id, [f"t{i}" for i in range(6)])
    svc.set_enabled_tools(db, b.id, ["t0", "t1"])
    with pytest.raises(ConflictError):
        svc.set_enabled_tools(db, b.id, ["t0", "t1", "t2"])


def test_tool_name():
    assert svc.tool_name("odeme", "get_payments") == "odeme__get_payments"
    assert svc.tool_name("odeme", "x" * 70) is None
    assert svc.tool_name("odeme", "ödeme listesi") is None


def test_audit_records_without_token(db):
    srv, _token = svc.create_server(db, "odeme", URL, "token")
    svc.rotate_token(db, srv.id)
    svc.refresh_tools(db, srv.id, fetch=fetch_of(tool("get_payments")))
    svc.set_enabled_tools(db, srv.id, ["get_payments"])
    svc.delete_server(db, srv.id)
    events = db.scalars(select(AuditEvent).where(AuditEvent.target_type == "mcp_server")).all()
    assert {e.action for e in events} == {"mcp.create", "mcp.rotate", "mcp.tools", "mcp.delete"}
    assert all("mcpt_" not in str(e.before) + str(e.after) for e in events)


def test_tenants_isolated_same_name_allowed(tenant2, db):
    svc.create_server(db, "odeme", URL, "none")
    set_tenant(db, tenant2)
    assert svc.list_servers(db) == []
    svc.create_server(db, "odeme", URL, "none")
    set_tenant(db, 1)
    assert len(db.scalars(select(McpServer)).all()) == 1


def test_url_change_clears_tool_cache_and_approvals(db):
    # Onaylanan araçlar o adresteki sunucu içindir; adres değişince yeni sunucunun araçları yeniden onaylanmalı.
    srv, _ = svc.create_server(db, "odeme", URL, "none")
    svc.refresh_tools(db, srv.id, fetch=fetch_of(tool("get_payments")))
    svc.set_enabled_tools(db, srv.id, ["get_payments"])
    svc.update_server(db, srv.id, active=False)
    assert srv.enabled_tools == ["get_payments"]  # sadece aç/kapat izinleri bozmaz
    svc.update_server(db, srv.id, url="https://other.example.com/mcp")
    assert (srv.tools, srv.enabled_tools, srv.last_checked_at) == ([], [], None)
