"""Ajan adımları kendi transaction'ında yazılır (DECISIONS #69): worker yarıda ölürse iz kalır.

Gerçek commit'ler ve gerçek worker döngüsü: db fixture'ının tek transaction'ı bu davranışı gösteremez.
"""
from datetime import timedelta

import pytest
from sqlalchemy import delete, func, select, update

from app import worker
from app.agent.adapters.base import ModelReply, ToolCall
from app.core.db import tenant_session
from app.models.enums import JobStatus, RunStatus, StepType, TicketStatus
from app.models.tables import AgentRun, AgentStep, Job, PendingAction, Ticket
from app.services import agent_runs


class Killed(BaseException):
    """Worker sürecinin ölmesi: `except Exception` yakalayamaz."""


class Scripted:
    model = "scripted"

    def __init__(self, *turns):
        self.turns = list(turns)

    def generate(self, messages, tools):
        turn = self.turns.pop(0)
        return turn() if callable(turn) else turn


def _die():
    raise Killed


DONE = ModelReply(text="Durum değişikliğini önerdim.")


@pytest.fixture
def queued(postgres):
    """Commit'lenmiş run + kuyruk işi + bir durum önerisi çağrısı. Sonda siler."""
    with tenant_session(1) as s:
        ticket_id = s.scalar(select(Ticket.id).where(Ticket.status == TicketStatus.OPEN).order_by(Ticket.id).limit(1))
        run_id = agent_runs.create_run(s, "talebi işleme al", "test", None).id
        s.commit()
    propose = ModelReply(text=None, tool_calls=[ToolCall("update_ticket_status", {
        "ticket_id": ticket_id, "status": "IN_PROGRESS", "reason": "inceleme başladı"})])
    yield run_id, propose
    with tenant_session(1) as s:
        s.execute(delete(Job).where(Job.payload["run_id"].astext == str(run_id)))
        s.execute(delete(PendingAction).where(PendingAction.run_id == run_id))
        s.execute(delete(AgentRun).where(AgentRun.id == run_id))
        s.commit()


def _state(run_id):
    """Ayrı bağlantıdan, yani sadece commit edilmiş olanlar."""
    with tenant_session(1) as s:
        steps = [(st.step_no, st.type) for st in s.scalars(
            select(AgentStep).where(AgentStep.run_id == run_id).order_by(AgentStep.step_no))]
        actions = s.scalar(select(func.count()).select_from(PendingAction).where(PendingAction.run_id == run_id))
        return steps, actions, s.get(AgentRun, run_id).status


def _run(monkeypatch, *turns):
    model = Scripted(*turns)
    monkeypatch.setattr(worker, "get_model", lambda: model)
    return worker.run_once()


def test_steps_are_visible_while_run_continues(queued, monkeypatch):
    run_id, propose = queued
    seen = []

    def look():
        seen.append(_state(run_id))
        return DONE
    _run(monkeypatch, propose, look)
    # Adım görünür; öneri iş bitmeden insanın önüne düşmez.
    assert seen == [([(0, StepType.APPROVAL_REQUEST)], 0, RunStatus.RUNNING)]
    assert _state(run_id) == ([(0, StepType.APPROVAL_REQUEST), (1, StepType.FINAL)], 1, RunStatus.WAITING_APPROVAL)


def test_dead_worker_leaves_steps_and_retry_continues_numbering(queued, monkeypatch):
    run_id, propose = queued
    with pytest.raises(Killed):
        _run(monkeypatch, propose, _die)
    assert _state(run_id) == ([(0, StepType.APPROVAL_REQUEST)], 0, RunStatus.RUNNING)

    with tenant_session(1) as s:  # heartbeat kesildi: iş bayatladı, başka worker alır
        s.execute(update(Job).where(Job.payload["run_id"].astext == str(run_id))
                  .values(locked_at=Job.locked_at - timedelta(hours=1)))
        s.commit()
    _run(monkeypatch, propose, DONE)
    steps, actions, status = _state(run_id)
    assert steps == [(0, StepType.APPROVAL_REQUEST), (1, StepType.ERROR),
                     (2, StepType.APPROVAL_REQUEST), (3, StepType.FINAL)]
    assert actions == 1 and status == RunStatus.WAITING_APPROVAL  # öneri iki kez oluşmadı
    with tenant_session(1) as s:
        marker = s.scalar(select(AgentStep.output).where(AgentStep.run_id == run_id, AgentStep.step_no == 1))
    assert marker == {"error": agent_runs.INTERRUPTED}


def _boom(entry):
    raise ValueError("maskelenemedi")


@pytest.mark.parametrize("to_step", [lambda entry: {"type": None}, _boom], ids=["not-null", "hata"])
def test_unsaved_step_rolls_back_the_whole_attempt(queued, monkeypatch, to_step):
    # İzi yazılamayan bir önerinin kalması kabul edilmez: deneme geri alınır, iş yeniden kuyruğa girer.
    run_id, propose = queued
    monkeypatch.setattr(agent_runs, "_to_step", to_step)
    _run(monkeypatch, propose, DONE)
    assert _state(run_id) == ([], 0, RunStatus.RUNNING)
    with tenant_session(1) as s:
        assert s.scalar(select(Job.status).where(Job.payload["run_id"].astext == str(run_id))) == JobStatus.QUEUED


def test_start_run_stays_in_callers_transaction(postgres):
    # Eval start_run'ı rollback ile koşar: geride adım bırakmamalı.
    with tenant_session(1) as s:
        run_id = agent_runs.start_run(s, "merhaba", Scripted(ModelReply(text="tamam"))).id
        s.rollback()
        assert s.scalar(select(func.count()).select_from(AgentStep).where(AgentStep.run_id == run_id)) == 0
