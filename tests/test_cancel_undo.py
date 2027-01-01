"""Vazgeçme, geri alma ve müşterinin talebini geri çekmesi (DECISIONS #76)."""
import threading

import pytest
from sqlalchemy import delete, func, select, update

from app.agent.adapters.base import ModelReply, ToolCall
from app.core import config
from app.core.db import tenant_session
from app.core.errors import ConflictError, InvalidTransitionError
from app.models.enums import ActionStatus, JobStatus, MessageKind, Role, RunStatus, TicketStatus
from app.models.tables import (
    AgentRun,
    AgentStep,
    AuditEvent,
    Job,
    PendingAction,
    Subscription,
    Ticket,
    TicketMessage,
    WebhookDelivery,
)
from app.services import actions, agent_runs, audit, customers, overview, tickets, traces, webhooks
from tests.test_run_steps import _run as run_worker
from tests.test_track import _track

RUNS = "/api/v1/agent/runs"
ACTIONS = "/api/v1/agent/pending-actions"


def _ticket(db, status=TicketStatus.OPEN) -> Ticket:
    return tickets.search_tickets(db, status=status, limit=1)[0]


def _waiting(db, tool="update_ticket_status", args=None, started_by="temsilci@example.com", **kw) -> PendingAction:
    """Onay bekleyen görev + bir öneri."""
    run = AgentRun(question="test", model="test", status=RunStatus.WAITING_APPROVAL, started_by=started_by, **kw)
    db.add(run)
    db.flush()
    return actions.propose(db, run.id, tool, args or {"ticket_id": _ticket(db).id, "status": "RESOLVED"}, "deneme")


def _events(db, action):
    return db.scalars(select(AuditEvent).where(AuditEvent.action == action).order_by(AuditEvent.id)).all()


# ---------- Görevden vazgeçme ----------

def test_cancel_closes_run_and_its_proposals(client, as_role, db):
    a = _waiting(db)
    db.commit()
    r = as_role(Role.AGENT).post(f"{RUNS}/{a.run_id}/cancel", json={"note": " yanlış talep "})
    assert r.status_code == 200, r.text
    db.expire_all()
    assert db.get(AgentRun, a.run_id).status == RunStatus.CANCELLED and a.status == ActionStatus.CANCELLED
    with pytest.raises(InvalidTransitionError):  # vazgeçilen öneri artık onaylanamaz
        actions.approve(db, a.id, "x")
    e = _events(db, audit.RUN_CANCELLED)[-1]
    assert e.actor == "temsilci@example.com" and e.after["note"] == "yanlış talep"
    assert e.after["actions"] == [{"tool": "update_ticket_status", "args": a.args}]
    out = client.get(f"{RUNS}/{a.run_id}").json()["data"]
    assert out["cancelled"]["by"] == "temsilci@example.com" and out["cancelled"]["note"] == "yanlış talep"


def test_cancel_returns_the_original_text_for_editing(as_role, db):
    """Kayıtlı soru maskeli; düzenlemek için gerçek metin döner."""
    run = agent_runs.create_run(db, "Müşterinin telefonu 0532 123 45 67, talebe bak", "temsilci@example.com", None,
                                target_ticket_id=_ticket(db).id)
    db.commit()
    assert "0532" not in run.question
    data = as_role(Role.AGENT).post(f"{RUNS}/{run.id}/cancel", json={}).json()["data"]
    assert data == {"question": "Müşterinin telefonu 0532 123 45 67, talebe bak", "ticket_id": run.target_ticket_id}


def test_only_starter_or_approver_cancels(as_role, db):
    a = _waiting(db, started_by="baskasi@example.com")
    db.commit()
    assert as_role(Role.AGENT).post(f"{RUNS}/{a.run_id}/cancel", json={}).status_code == 403
    assert as_role(Role.VIEWER).post(f"{RUNS}/{a.run_id}/cancel", json={}).status_code == 403
    assert as_role(Role.APPROVER).post(f"{RUNS}/{a.run_id}/cancel", json={}).status_code == 200


@pytest.mark.parametrize("status", [ActionStatus.APPROVED, ActionStatus.EXECUTED, ActionStatus.UNKNOWN])
def test_cannot_cancel_after_an_action_was_approved(client, db, status):
    a = _waiting(db)
    a.status = status
    db.commit()
    assert client.post(f"{RUNS}/{a.run_id}/cancel", json={}).status_code == 409
    assert db.get(AgentRun, a.run_id).status == RunStatus.WAITING_APPROVAL


def test_finished_run_cannot_be_cancelled(client, db):
    a = _waiting(db)
    db.get(AgentRun, a.run_id).status = RunStatus.DONE
    db.commit()
    assert client.post(f"{RUNS}/{a.run_id}/cancel", json={}).status_code == 409


def test_cancelled_runs_hidden_unless_asked(client, db):
    a = _waiting(db)
    before = overview.overview(db)
    agent_runs.cancel_run(db, a.run_id, "x", any_run=True)
    db.commit()
    ids = lambda **kw: [r["run"].id for r in traces.list_runs(db, **kw)]  # noqa: E731
    assert a.run_id not in ids() and a.run_id in ids(status=RunStatus.CANCELLED)
    assert a.run_id not in [r.id for r, _ in agent_runs.recent_runs(db)]
    after = overview.overview(db)
    assert after["runs"] == before["runs"] - 1 and after["funnel"]["proposed"] == before["funnel"]["proposed"] - 1
    assert after["approval_wait_minutes"] == before["approval_wait_minutes"]  # vazgeçmek karar süresi değil


@pytest.fixture
def queued(postgres):
    """Commit'lenmiş run + kuyruk işi; sonda siler."""
    with tenant_session(1) as s:
        ticket_id = s.scalar(select(Ticket.id).where(Ticket.status == TicketStatus.OPEN).order_by(Ticket.id).limit(1))
        run_id = agent_runs.create_run(s, "talebi işleme al", "test", None).id
        s.commit()
    yield run_id, ticket_id
    with tenant_session(1) as s:
        s.execute(delete(Job).where(Job.payload["run_id"].astext == str(run_id)))
        s.execute(delete(PendingAction).where(PendingAction.run_id == run_id))
        s.execute(delete(AgentRun).where(AgentRun.id == run_id))
        s.execute(update(Ticket).where(Ticket.id == ticket_id).values(status=TicketStatus.OPEN))
        s.commit()


def _cancel(run_id):
    with tenant_session(1) as s:
        agent_runs.cancel_run(s, run_id, "test", any_run=True)
        s.commit()


def _propose(ticket_id):
    return ModelReply(text=None, tool_calls=[ToolCall("update_ticket_status", {
        "ticket_id": ticket_id, "status": "IN_PROGRESS", "reason": "inceleme başladı"})])


@pytest.mark.parametrize("more_steps", [True, False], ids=["sonraki adımda", "son cevapta"])
def test_cancel_stops_a_running_agent(queued, monkeypatch, more_steps):
    """Model düşünürken vazgeçilir: vazgeçme beklemez, öneri kaydedilmez, iş yeniden denenmez."""
    run_id, ticket_id = queued
    asked = []

    def think():
        asked.append(1)
        t = threading.Thread(target=_cancel, args=(run_id,))
        t.start()
        t.join(timeout=5)
        assert not t.is_alive(), "vazgeçme, çalışan ajanın kilidini bekledi"
        return _propose(ticket_id) if more_steps else ModelReply(text="bitti")

    def never():
        raise AssertionError("vazgeçilen görevde model yeniden çağrıldı")
    run_worker(monkeypatch, _propose(ticket_id), think, never)
    with tenant_session(1) as s:
        assert s.get(AgentRun, run_id).status == RunStatus.CANCELLED and asked == [1]
        assert s.scalar(select(func.count()).select_from(PendingAction).where(PendingAction.run_id == run_id)) == 0
        assert s.scalar(select(func.count()).select_from(AgentStep).where(AgentStep.run_id == run_id)) == 1
        assert s.scalar(select(Job.status).where(Job.payload["run_id"].astext == str(run_id))) == JobStatus.DONE


@pytest.mark.parametrize("first", ["approve", "cancel"])
def test_approve_and_cancel_race_has_one_winner(queued, first):
    """Gerçek iki bağlantı: ikincisi birincinin commit'ini bekler ve reddedilir."""
    run_id, ticket_id = queued
    with tenant_session(1) as s:
        s.get(AgentRun, run_id).status = RunStatus.WAITING_APPROVAL
        action_id = actions.propose(s, run_id, "update_ticket_status",
                                    {"ticket_id": ticket_id, "status": "IN_PROGRESS"}, "x").id
        s.commit()

    def approve(s):
        actions.approve(s, action_id, "onaylayan")
        agent_runs.enqueue_continue(s, run_id)

    def cancel(s):
        agent_runs.cancel_run(s, run_id, "vazgeçen", any_run=True)
    one, two = (approve, cancel) if first == "approve" else (cancel, approve)
    result = {}

    def second():
        with tenant_session(1) as s2:
            try:
                two(s2)
                s2.commit()
                result["two"] = "yazdı"
            except (ConflictError, InvalidTransitionError):
                s2.rollback()
                result["two"] = "reddedildi"
    with tenant_session(1) as s1:
        one(s1)
        t = threading.Thread(target=second)
        t.start()
        t.join(timeout=1)
        assert t.is_alive(), "ikinci işlem birinciyi beklemedi"
        s1.commit()
        t.join(timeout=10)
    assert result == {"two": "reddedildi"}
    with tenant_session(1) as s:
        got = (s.get(AgentRun, run_id).status, s.get(PendingAction, action_id).status, s.get(Ticket, ticket_id).status)
    assert got == ((RunStatus.RUNNING, ActionStatus.EXECUTED, TicketStatus.IN_PROGRESS) if first == "approve"
                   else (RunStatus.CANCELLED, ActionStatus.CANCELLED, TicketStatus.OPEN))


# ---------- Uygulanan işlemi geri alma ----------

def test_undo_status_restores_even_a_resolved_ticket(client, db):
    a = _waiting(db)
    db.commit()
    assert client.post(f"{ACTIONS}/{a.id}/approve", json={}).json()["data"]["undoable"] is True
    assert db.get(Ticket, a.args["ticket_id"]).status == TicketStatus.RESOLVED
    out = client.post(f"{ACTIONS}/{a.id}/undo", json={"note": "ajan yanlış anladı"}).json()["data"]
    assert out["status"] == "UNDONE" and out["undoable"] is False
    assert out["undone"]["by"] == "sahip@example.com" and out["undone"]["note"] == "ajan yanlış anladı"
    db.expire_all()
    assert db.get(Ticket, a.args["ticket_id"]).status == TicketStatus.OPEN
    e = _events(db, audit.ACTION_UNDONE)[-1]
    assert (e.before, e.after) == ({"status": "EXECUTED"}, {"status": "UNDONE", "note": "ajan yanlış anladı",
                                                            "tool": a.tool_name, "args": a.args})
    assert client.post(f"{ACTIONS}/{a.id}/undo", json={}).status_code == 409  # ikinci kez yok


def test_undo_triage_restores_only_changed_fields(db):
    t = _ticket(db)
    old = (t.priority, t.category)
    new = "LOW" if t.priority != "LOW" else "HIGH"
    a = _waiting(db, "update_ticket_triage", {"ticket_id": t.id, "priority": new, "category": str(t.category)})
    actions.approve(db, a.id, "x")
    assert a.undo == {"priority": str(old[0])}
    actions.undo(db, a.id, "x")
    assert (t.priority, t.category) == old


def test_undo_plan_keeps_history(db):
    _, plan = customers.get_customer_with_plan(db, 1)
    a = _waiting(db, "change_customer_plan", {"customer_id": 1, "plan_code": "PRO" if plan.code != "PRO" else "ENTERPRISE"})
    n = len(customers.plan_history(db, 1))
    actions.approve(db, a.id, "x")
    actions.undo(db, a.id, "x", "yanlış müşteri")
    assert customers.get_customer_with_plan(db, 1)[1].code == plan.code
    history = customers.plan_history(db, 1)
    assert len(history) == n + 2 and sum(h.ended_at is None for h in history) == 1
    assert "yanlış müşteri" in history[-1].change_reason


def test_undo_note_removes_it_but_audit_keeps_the_text(db):
    t = _ticket(db)
    a = _waiting(db, "add_internal_note", {"ticket_id": t.id, "body": "yanlış not"})
    actions.approve(db, a.id, "x")
    message_id = a.undo["message_id"]
    actions.undo(db, a.id, "x")
    assert db.get(TicketMessage, message_id) is None
    assert _events(db, audit.MESSAGE_REMOVED)[-1].before["body"] == "yanlış not"


def test_undo_refused_when_record_changed_since(db):
    a = _waiting(db, args={"ticket_id": _ticket(db).id, "status": "IN_PROGRESS"})
    actions.approve(db, a.id, "x")
    tickets.update_ticket(db, a.args["ticket_id"], status=TicketStatus.WAITING)
    with pytest.raises(ConflictError):
        actions.undo(db, a.id, "x")
    assert a.status == ActionStatus.EXECUTED and db.get(Ticket, a.args["ticket_id"]).status == TicketStatus.WAITING


def test_external_and_older_actions_cannot_be_undone(db):
    a = _waiting(db)
    a.status = ActionStatus.EXECUTED  # bu özellikten önce uygulanmış: eski değer kayıtlı değil
    with pytest.raises(ConflictError):
        actions.undo(db, a.id, "x")
    a.undo, a.external = {"status": "OPEN"}, {"server_id": 1, "server": "s", "url": "https://x.example", "tool": "t"}
    with pytest.raises(ConflictError, match="Dış sisteme"):
        actions.undo(db, a.id, "x")


def test_undo_tells_the_endpoint_that_heard_about_the_action(db):
    from app.models.tables import WebhookEndpoint
    for events in (["action.executed"], ["reply.approved"]):
        db.add(WebhookEndpoint(url="https://x.example/h", events=events, active=True, secret_version=1))
    db.flush()
    a = _waiting(db)
    actions.approve(db, a.id, "x")
    actions.undo(db, a.id, "x")
    rows = db.scalars(select(WebhookDelivery).order_by(WebhookDelivery.created_at)).all()
    assert sorted(r.event for r in rows) == ["action.executed", "action.undone"]
    assert len({r.endpoint_id for r in rows}) == 1
    assert "action.undone" not in webhooks.EVENTS  # ayrıca abone olunmaz


# ---------- Taslağı atma ----------

def test_discard_draft(client, as_role, db):
    t = _ticket(db)
    m = tickets.add_message(db, t.id, kind=MessageKind.DRAFT, author="OpsAgent", body="yanlış taslak")
    db.commit()
    url = f"/api/v1/tickets/{t.id}/drafts/{m.id}/discard"
    assert as_role(Role.VIEWER).post(url, json={}).status_code == 403
    assert as_role(Role.AGENT).post(url, json={}).status_code == 200
    assert client.post(f"/api/v1/tickets/{t.id}/drafts/{m.id}/approve", json={}).status_code == 404
    assert _events(db, audit.DRAFT_DISCARDED)[-1].before["body"] == "yanlış taslak"


def test_sent_reply_cannot_be_discarded(client, db):
    t = _ticket(db)
    m = tickets.add_message(db, t.id, kind=MessageKind.DRAFT, author="OpsAgent", body="cevap")
    tickets.approve_draft(db, t.id, m.id, "x")
    db.commit()
    assert client.post(f"/api/v1/tickets/{t.id}/drafts/{m.id}/discard", json={}).status_code == 409


# ---------- Müşteri talebini geri çeker ----------

ORIGIN = {"origin": config.BASE_URL}


def test_customer_withdraws_ticket(anon_client, db, mailer):
    path, t = _track(db, mailer)
    run = db.scalars(select(AgentRun).where(AgentRun.target_ticket_id == t.id)).one()
    draft = tickets.add_message(db, t.id, kind=MessageKind.DRAFT, author="OpsAgent", body="taslak")
    db.commit()
    queue = lambda: overview.overview(db)  # noqa: E731
    before = queue()
    assert "Talebimi geri çek" in anon_client.get(path).text
    assert anon_client.post(f"{path}/withdraw").status_code == 403  # başka siteden
    r = anon_client.post(f"{path}/withdraw", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == path
    db.expire_all()
    assert t.status == TicketStatus.WITHDRAWN and run.status == RunStatus.CANCELLED
    page = anon_client.get(path).text
    assert "Geri çekildi" in page and "/reply" not in page and "/withdraw" not in page
    after = queue()
    assert after["open_tickets"] == before["open_tickets"] - 1
    assert after["pending_approvals"] == before["pending_approvals"] - 1
    assert str(draft.id) not in [i["id"] for i in after["queue"] if i["kind"] == "draft"]
    assert anon_client.post(f"{path}/withdraw", headers=ORIGIN, follow_redirects=False).status_code == 303  # çift tık
    assert anon_client.post(f"{path}/reply", data={"body": "x"}, headers=ORIGIN).status_code == 409
    with pytest.raises(InvalidTransitionError):
        tickets.approve_draft(db, t.id, draft.id, "x")
    assert len(_events(db, audit.TICKET_WITHDRAWN)) == 1


def test_withdrawn_ticket_hidden_unless_asked(client, db):
    t = _ticket(db)
    t.status = TicketStatus.WITHDRAWN
    db.commit()
    ids = lambda q: [x["id"] for x in client.get(f"/api/v1/tickets?limit=200{q}").json()["data"]]  # noqa: E731
    assert t.id not in ids("") and ids("&status=WITHDRAWN") == [t.id]


def test_resolved_ticket_cannot_be_withdrawn(anon_client, db, mailer):
    path, t = _track(db, mailer)
    t.status = TicketStatus.RESOLVED
    db.commit()
    assert "Talebimi geri çek" not in anon_client.get(path).text
    assert anon_client.post(f"{path}/withdraw", headers=ORIGIN).status_code == 409


def test_staff_and_agent_cannot_set_withdrawn(client, db):
    t = _ticket(db)
    assert client.patch(f"/api/v1/tickets/{t.id}", json={"status": "WITHDRAWN"}).status_code == 409
    from app.agent.tools.read import Status
    assert "WITHDRAWN" not in Status.__args__


# ---------- Denetim kaydı hangi işlem olduğunu söyler ----------

def test_audit_rows_name_the_action_with_masked_values(db):
    t = _ticket(db)
    a = _waiting(db, "add_internal_note", {"ticket_id": t.id, "body": "telefon 0532 123 45 67"})
    actions.reject(db, a.id, "x", "gerek yok")
    after = _events(db, audit.ACTION_REJECTED)[-1].after
    assert after == {"status": "REJECTED", "note": "gerek yok", "tool": "add_internal_note", "args": {"ticket_id": t.id}}
    assert actions.audit_args(PendingAction(tool_name="x__y", args={"tel": "0532 123 45 67"}))["args"] != {
        "tel": "0532 123 45 67"}


def test_ticket_update_does_not_wait_for_an_agent_writing_a_draft(queued):
    """Ajan taslağı yazdı ama görevi sürüyor (commit yok): müşteri talebi yine de geri çekebilmeli."""
    _, ticket_id = queued
    done = []
    with tenant_session(1) as agent:
        tickets.add_message(agent, ticket_id, kind=MessageKind.DRAFT, author="OpsAgent", body="taslak")

        def other():
            with tenant_session(1) as s:
                tickets.lock_ticket(s, ticket_id)
                done.append(1)
        t = threading.Thread(target=other)
        t.start()
        t.join(timeout=5)
        waited = not done
        agent.rollback()
        t.join(timeout=10)
    assert not waited
