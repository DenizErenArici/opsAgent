"""Ajan araçları: kayıt defteri, okuma araçları (servisleri çağırır), hata mesajları."""
import json
from pathlib import Path

import pytest

from app.agent.adapters.base import ModelReply, ToolCall
from app.agent.adapters.mock import MockModel
from app.agent.loop import run_agent
from app.agent.tools import TOOLS, WRITE_TOOLS, build_tools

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
    assert plans[2]["invoice_limit"] == "sınırsız"


def test_loop_with_real_tools(db):
    model = MockModel([
        ModelReply(tool_calls=[ToolCall("search_tickets", {"status": "OPEN", "limit": 3})]),
        ModelReply(text="3 açık talep var."),
    ])
    answer, log = run_agent("açık talepler", model, build_tools(db))
    assert answer == "3 açık talep var." and log[0]["result"]["count"] == 3


def test_created_from_uses_turkey_day(db):
    # Bulgu 9: 3 Kasım 01:30 (TR) = 2 Kasım 22:30 UTC; "3 Kasım'dan itibaren" aramasında çıkmalı.
    from datetime import datetime, timezone
    from app.models.tables import Ticket

    t = db.get(Ticket, 1)
    t.created_at = datetime(2026, 11, 2, 22, 30, tzinfo=timezone.utc)
    t.category = "OTHER"
    db.flush()
    out = call(build_tools(db), "search_tickets", created_from="2026-11-03", category="OTHER",
               limit=20)
    assert 1 in [x["id"] for x in out["tickets"]]


def test_gemini_has_timeout_and_retry():
    # Bulgu 13: geçici 429/503 hatası görevi düşürmesin; asılı kalan istek zaman aşımına uğrasın.
    from app.agent.adapters.gemini import HTTP_OPTIONS
    assert HTTP_OPTIONS.timeout and HTTP_OPTIONS.retry_options.attempts >= 3
    assert {429, 503} <= set(HTTP_OPTIONS.retry_options.http_status_codes)


def test_db_error_in_one_tool_does_not_poison_the_run(db, monkeypatch):
    """Bir araçta SQL hatası (deadlock, zaman aşımı) transaction'ı 'aborted' bırakmamalı:
    sonraki araçlar ve run kaydı çalışmaya devam eder (savepoint)."""
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    from app.agent import tools as tools_mod

    def broken(s, a):
        s.execute(text("SELECT 1/0"))
    monkeypatch.setattr(tools_mod.TOOLS["list_plans"], "fn", broken)
    tools = tools_mod.build_tools(db)
    with pytest.raises(DBAPIError):
        tools["list_plans"]["fn"]()
    assert tools["get_ticket"]["fn"](ticket_id=1)["id"] == 1  # transaction hâlâ kullanılabilir


def test_list_plans_says_unlimited_not_null(db):
    """null 'sınırsız' mı 'bilinmiyor' mu belli değil: denetleyici 'sınırsız' yazan taslağa itiraz ediyordu (Aşama 4)."""
    plans = {p["code"]: p for p in call(build_tools(db), "list_plans")["plans"]}
    assert plans["ENTERPRISE"]["invoice_limit"] == "sınırsız" and plans["ENTERPRISE"]["user_limit"] == "sınırsız"
    assert plans["STARTER"]["invoice_limit"] == 50


def test_target_ticket_limits_write_tools(db):
    """Run bir talebe bağlıysa yazma araçları başka talebe/müşteriye yazamaz; okuma serbest."""
    from sqlalchemy import select
    from app.models.tables import AgentRun, Ticket
    t1, t2 = db.scalars(select(Ticket).order_by(Ticket.id).limit(2)).all()
    run = AgentRun(question="x", model="test", target_ticket_id=t1.id)
    db.add(run)
    db.flush()
    tools = build_tools(db, run.id, target_ticket_id=t1.id)
    for name, args in [("draft_reply", {"ticket_id": t2.id, "body": "Merhaba"}),
                       ("update_ticket_status", {"ticket_id": t2.id, "status": "RESOLVED", "reason": "çözüldü"})]:
        out = call(tools, name, **args)
        assert "error" in out and f"#{t1.id}" in out["error"], (name, out)
    if t2.customer_id != t1.customer_id:
        out = call(tools, "change_customer_plan", customer_id=t2.customer_id, plan_code="PRO", reason="istek")
        assert "error" in out and f"#{t1.id}" in out["error"]
    assert "error" not in call(tools, "get_ticket", ticket_id=t2.id)
    same = call(tools, "update_ticket_status", ticket_id=t1.id, status="RESOLVED", reason="çözüldü")
    assert "Bu görev sadece" not in same.get("error", "")  # kendi talebinde kısıt araya girmez


@pytest.mark.parametrize("lang", ["tr", "en"])
def test_every_tool_has_a_readable_name_in_the_panel(lang):
    path = Path(__file__).parents[1] / "frontend" / "src" / "locales" / f"{lang}.json"
    names = json.loads(path.read_text(encoding="utf-8"))["tools"]
    assert set(names) == {*TOOLS, *WRITE_TOOLS, "load_skill"}
