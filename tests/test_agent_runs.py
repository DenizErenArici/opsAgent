"""Ajan run'ları: agent_runs + agent_steps kaydı, süreler, hata durumları."""
from sqlalchemy import select

from app.agent.adapters.base import ModelReply, ToolCall
from app.agent.adapters.mock import MockModel
from app.models.enums import RunStatus, StepType
from app.models.tables import AgentStep
from app.services import agent_runs


def test_run_records_steps(db):
    model = MockModel([
        ModelReply(tool_calls=[ToolCall("search_tickets", {"status": "OPEN", "limit": 2})]),
        ModelReply(text="2 açık talep var."),
    ])
    run = agent_runs.start_run(db, "Açık talepleri göster", model)

    assert run.status == RunStatus.DONE and run.answer == "2 açık talep var."
    assert run.finished_at is not None
    steps = db.scalars(select(AgentStep).where(AgentStep.run_id == run.id)
                       .order_by(AgentStep.step_no)).all()
    assert [(s.step_no, s.type) for s in steps] == [(0, StepType.TOOL_CALL), (1, StepType.FINAL)]
    assert steps[0].tool_name == "search_tickets"
    assert steps[0].input == {"status": "OPEN", "limit": 2}
    assert steps[0].output["count"] == 2
    assert steps[1].output == {"text": "2 açık talep var."}
    assert all(s.latency_ms is not None and s.latency_ms >= 0 for s in steps)


def test_max_steps_marks_run_failed(db):
    model = MockModel([ModelReply(tool_calls=[ToolCall("list_plans", {})])] * 10)
    run = agent_runs.start_run(db, "sonsuz", model, max_steps=3)
    assert run.status == RunStatus.FAILED
    assert run.steps[-1].type == StepType.ERROR
    assert run.steps[-1].output == {"reason": "max_steps"}


def test_model_error_does_not_crash(db):
    class Broken:
        def generate(self, messages, tools):
            raise RuntimeError("kota doldu")

    run = agent_runs.start_run(db, "x", Broken())
    assert run.status == RunStatus.FAILED
    assert run.steps[-1].type == StepType.ERROR
    assert "kota doldu" in run.steps[-1].output["error"]


def test_model_name_recorded(db):
    run = agent_runs.start_run(db, "x", MockModel([ModelReply(text="tamam")]))
    assert run.model == "MockModel"


# ---------- Denetim düzeltmeleri (9 Aralık) ----------


def test_model_error_after_proposal_keeps_steps_and_waits(db):
    # Bulgu 1: öneriden sonra model hata verirse adımlar kaybolmamalı, öneri sahipsiz kalmamalı.
    from app.models.enums import TicketStatus
    from app.services import tickets as tickets_service

    t = tickets_service.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]

    class FailsSecondTurn(MockModel):
        def generate(self, messages, tools):
            if any(m["role"] == "tool" for m in messages):
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return super().generate(messages, tools)

    model = FailsSecondTurn([ModelReply(tool_calls=[ToolCall(
        "update_ticket_status", {"ticket_id": t.id, "status": "WAITING", "reason": "bilgi bekleniyor"})])])
    run = agent_runs.start_run(db, "x", model)
    assert [s.type for s in run.steps] == [StepType.APPROVAL_REQUEST, StepType.ERROR]
    assert "429" in run.steps[-1].output["error"]
    assert run.status == RunStatus.WAITING_APPROVAL  # öneri insan kararını bekliyor


def test_empty_final_answer_marks_failed(db):
    # Bulgu 8: güvenlik filtresi vb. yüzünden boş cevap "tamamlandı" sayılmamalı.
    run = agent_runs.start_run(db, "x", MockModel([ModelReply(text=None)]))
    assert run.status == RunStatus.FAILED
