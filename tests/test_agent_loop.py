"""Ajan döngüsü testleri. Veritabanı ve ağ gerekmez: MockModel + sahte araçlar."""
from app.agent.adapters.base import ModelReply, ToolCall
from app.agent.adapters.mock import MockModel
from app.agent.loop import run_agent

TICKET = {"id": 42, "subject": "Fatura PDF açılmıyor", "status": "açık"}
TICKET_PARAMS = {
    "type": "object",
    "properties": {"ticket_id": {"type": "integer"}},
    "required": ["ticket_id"],
}
TOOLS = {
    "get_ticket": {
        "fn": lambda ticket_id: TICKET if ticket_id == 42 else {"error": "talep yok"},
        "description": "Destek talebini getirir.",
        "parameters": TICKET_PARAMS,
    },
}


def test_tool_then_final_answer():
    model = MockModel([
        ModelReply(tool_calls=[ToolCall("get_ticket", {"ticket_id": 42})]),
        ModelReply(text="Talep 42 açık."),
    ])
    answer, log = run_agent("42 numaralı talep ne durumda?", model, TOOLS)

    assert answer == "Talep 42 açık."
    assert [s["type"] for s in log] == ["tool", "final"]
    assert log[0]["result"] == TICKET
    # İkinci çağrıda model araç sonucunu görmüş olmalı.
    assert model.calls[1][-1] == {"role": "tool", "name": "get_ticket", "content": TICKET}


def test_unknown_tool_does_not_crash():
    model = MockModel([
        ModelReply(tool_calls=[ToolCall("olmayan_arac", {})]),
        ModelReply(text="Bunu yapamıyorum."),
    ])
    answer, log = run_agent("x", model, TOOLS)

    assert answer == "Bunu yapamıyorum."
    assert log[0]["result"] == {"error": "bilinmeyen araç: olmayan_arac"}


def test_wrong_arguments_return_error():
    model = MockModel([
        ModelReply(tool_calls=[ToolCall("get_ticket", {"yanlis": 1})]),
        ModelReply(text="tamam"),
    ])
    _, log = run_agent("x", model, TOOLS)

    assert log[0]["result"]["error"].startswith("TypeError")


def test_stops_at_max_steps():
    # Model hiç "bitti" demiyor: döngü sonsuza gitmemeli.
    model = MockModel([ModelReply(tool_calls=[ToolCall("get_ticket", {"ticket_id": 42})])] * 10)
    answer, log = run_agent("x", model, TOOLS, max_steps=3)

    assert len(model.calls) == 3
    assert log[-1] == {"step": 3, "type": "stopped", "reason": "max_steps", "latency_ms": 0}
    assert "limit" in answer


def test_tool_crash_does_not_leak_details():
    # Bulgu 6: beklenmeyen araç hatasının ayrıntısı (SQL vb.) modele ve kayda gitmesin.
    def boom():
        raise RuntimeError("SELECT gizli_kolon FROM tickets")

    tools = {"boom": {"fn": boom, "description": "x", "parameters": {"type": "object"}}}
    model = MockModel([ModelReply(tool_calls=[ToolCall("boom", {})]), ModelReply(text="ok")])
    _, log = run_agent("x", model, tools)
    assert "SELECT" not in log[0]["result"]["error"]
