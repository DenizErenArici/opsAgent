"""Faz C: token, maliyet ve hata kodu kaydı."""
from decimal import Decimal
from types import SimpleNamespace

import httpx

from app.agent import pricing
from app.agent.adapters.base import ModelReply, ToolCall
from app.agent.adapters.gemini import usage_of
from app.agent.adapters.mock import MockModel
from app.agent.adapters.ollama import OllamaModel
from app.agent.loop import run_agent
from app.models.enums import RunStatus
from app.services import agent_runs


def test_price_per_million_tokens():
    # $0.30 girdi + $2.50 çıktı (1M token başına, ücretli katman)
    assert pricing.cost_usd("gemini-3.5-flash-lite", 1_000_000, 1_000_000) == Decimal("2.80")
    assert pricing.cost_usd("gemini-3.5-flash-lite", 1000, 200) == Decimal("0.0008")


def test_unknown_model_has_no_cost_not_zero():
    # Fiyatı bilinmeyen model "bedava" sayılmamalı: rapor toplamı yanlış düşük çıkar.
    assert pricing.cost_usd("gemini-9-ultra", 1000, 1000) is None


def test_gemini_output_includes_thinking_tokens():
    # Düşünme token'ları da çıktı fiyatından faturalanır.
    usage = SimpleNamespace(prompt_token_count=120, candidates_token_count=30, thoughts_token_count=50)
    assert usage_of(SimpleNamespace(usage_metadata=usage)) == (120, 80)
    assert usage_of(SimpleNamespace(usage_metadata=None)) == (None, None)


def test_ollama_reports_tokens_and_zero_cost():
    def handler(req):
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "tamam"},
                                         "prompt_eval_count": 321, "eval_count": 12})
    m = OllamaModel(client=httpx.Client(transport=httpx.MockTransport(handler)))
    r = m.generate([{"role": "user", "content": "x"}], [])
    assert (r.input_tokens, r.output_tokens, r.cost_usd) == (321, 12, Decimal(0))


def test_loop_puts_usage_on_the_step_that_made_the_call():
    model = MockModel([
        ModelReply(tool_calls=[ToolCall("a", {}), ToolCall("a", {})], input_tokens=100, output_tokens=10,
                   cost_usd=Decimal("0.001")),
        ModelReply(text="bitti", input_tokens=150, output_tokens=20, cost_usd=Decimal("0.002")),
    ])
    tools = {"a": {"fn": lambda: {"ok": True}, "description": "", "parameters": {}}}
    _, log = run_agent("x", model, tools)
    # Aynı model cevabındaki ikinci araç adımı token'ı tekrar saymaz (toplam iki kez yazılmasın).
    assert [(e.get("input_tokens"), e.get("cost_usd")) for e in log] == [
        (100, Decimal("0.001")), (None, None), (150, Decimal("0.002"))]


def test_steps_store_tokens_and_cost(db):
    run = agent_runs.start_run(db, "x", MockModel([
        ModelReply(text="tamam", input_tokens=500, output_tokens=40, cost_usd=Decimal("0.00025"))]))
    st = run.steps[0]
    assert (st.input_tokens, st.output_tokens, st.cost_usd) == (500, 40, Decimal("0.00025"))
    assert run.failure_code is None


def test_failure_codes(db):
    class Down:
        def generate(self, messages, tools):
            raise httpx.ConnectError("kapalı")

    assert agent_runs.start_run(db, "x", Down()).failure_code == "MODEL_ERROR"
    empty = agent_runs.start_run(db, "x", MockModel([ModelReply(text="")]))
    assert (empty.status, empty.failure_code) == (RunStatus.FAILED, "EMPTY_ANSWER")
    loop_forever = MockModel([ModelReply(tool_calls=[ToolCall("list_plans", {})])] * 3)
    assert agent_runs.start_run(db, "x", loop_forever, max_steps=2).failure_code == "MAX_STEPS"


def test_run_out_totals_and_panel(db, client):
    from app.api.v1.agent import run_out
    run = agent_runs.start_run(db, "x", MockModel([
        ModelReply(tool_calls=[ToolCall("list_plans", {})], input_tokens=1000, output_tokens=100,
                   cost_usd=Decimal("0.00055")),
        ModelReply(text="tamam", input_tokens=1200, output_tokens=50, cost_usd=Decimal("0.000485"))]))
    out = run_out(db, run)
    assert (out.input_tokens, out.output_tokens, out.cost_usd) == (2200, 150, Decimal("0.001035"))
    html = client.get(f"/agent/runs/{run.id}").text
    assert "2200 / 150 token" in html and "$0.001035" in html


def test_failure_code_shown_in_panel(db, client):
    run = agent_runs.start_run(db, "x", MockModel([ModelReply(text="")]))
    assert "EMPTY_ANSWER" in client.get(f"/agent/runs/{run.id}").text


def test_unknown_cost_is_not_shown_as_zero(db):
    from app.api.v1.agent import run_out
    run = agent_runs.start_run(db, "x", MockModel([ModelReply(text="tamam")]))  # mock: kullanım yok
    out = run_out(db, run)
    assert out.cost_usd is None and out.input_tokens is None


def test_money_is_plain_text_in_json():
    from app.schemas.agent import StepOut
    st = StepOut(step_no=0, type="FINAL", tool_name=None, input=None, output=None, latency_ms=1,
                 model="qwen3:8b", input_tokens=1, output_tokens=1, cost_usd=Decimal("0E-8"),
                 created_at="2026-12-11T00:00:00Z")
    assert st.model_dump(mode="json")["cost_usd"] == "0.00000000"


def test_total_is_unknown_if_a_priced_model_step_has_no_cost():
    from types import SimpleNamespace as NS

    from app.api.v1.agent import _cost_total
    # Gemini adımı (token var, fiyat tabloda yok) + Ollama adımı (0): toplam "$0" değil bilinmiyor.
    steps = [NS(input_tokens=100, cost_usd=None), NS(input_tokens=50, cost_usd=Decimal(0))]
    assert _cost_total(steps) is None
    # Araç adımı (model çağrısı yok, token yok) toplamı bozmaz.
    steps = [NS(input_tokens=100, cost_usd=Decimal("0.001")), NS(input_tokens=None, cost_usd=None)]
    assert _cost_total(steps) == Decimal("0.001")
    assert _cost_total([NS(input_tokens=None, cost_usd=None)]) is None
