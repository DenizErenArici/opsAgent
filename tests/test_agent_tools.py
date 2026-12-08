"""Ajan araçları: kayıt defteri, okuma araçları (servisleri çağırır), hata mesajları."""
from app.agent.adapters.base import ModelReply, ToolCall
from app.agent.adapters.mock import MockModel
from app.agent.loop import run_agent
from app.agent.tools import build_tools

READ_TOOLS = {"search_tickets", "get_ticket", "get_customer_plan", "list_plans"}


def call(tools, name, **args):
    return tools[name]["fn"](**args)


def test_registry_has_specs(db):
    tools = build_tools(db)
    assert READ_TOOLS <= set(tools)
    for name, t in tools.items():
        assert len(t["description"]) > 30, name  # model aracı bu açıklamadan seçer
        assert t["parameters"]["type"] == "object", name


def test_search_tickets_is_compact(db):
    out = call(build_tools(db), "search_tickets", status="OPEN", category="PAYMENT")
    assert 0 < out["count"] <= 10
    t = out["tickets"][0]
    assert "body" not in t  # 300 talebin metni modele gitmesin; detay get_ticket ile
    assert t["status"] == "OPEN" and t["category"] == "PAYMENT"


def test_search_tickets_date_filter(db):
    out = call(build_tools(db), "search_tickets", category="PAYMENT", created_from="2026-11-03")
    assert out["count"] >= 5 and all(t["created_at"] >= "2026-11-03" for t in out["tickets"])


def test_bad_argument_returns_fixable_error(db):
    tools = build_tools(db)
    out = call(tools, "search_tickets", limit=500)
    assert "error" in out and "limit" in out["error"]
    out = call(tools, "get_ticket", ticket_id="abc")
    assert "error" in out and "ticket_id" in out["error"]
    out = call(tools, "search_tickets", status="CLOSED")
    assert "error" in out and "status" in out["error"]


def test_get_ticket_has_plan_and_recent_messages(db):
    out = call(build_tools(db), "get_ticket", ticket_id=1)
    assert out["id"] == 1 and out["body"] and out["customer"]["plan_code"]
    assert 1 <= len(out["messages"]) <= 5


def test_not_found_is_error_not_crash(db):
    out = call(build_tools(db), "get_ticket", ticket_id=9999)
    assert out == {"error": "Talep 9999 bulunamadı"}


def test_customer_plan_and_list_plans(db):
    tools = build_tools(db)
    out = call(tools, "get_customer_plan", customer_id=1)
    assert out["plan"]["code"] in {"STARTER", "PRO", "ENTERPRISE"}
    assert isinstance(out["plan"]["monthly_price"], str)  # JSON'a girebilsin
    plans = call(tools, "list_plans")["plans"]
    assert [p["code"] for p in plans] == ["STARTER", "PRO", "ENTERPRISE"]
    assert plans[2]["invoice_limit"] is None


def test_loop_with_real_tools(db):
    model = MockModel([
        ModelReply(tool_calls=[ToolCall("search_tickets", {"status": "OPEN", "limit": 3})]),
        ModelReply(text="3 açık talep var."),
    ])
    answer, log = run_agent("açık talepler", model, build_tools(db))
    assert answer == "3 açık talep var." and log[0]["result"]["count"] == 3
