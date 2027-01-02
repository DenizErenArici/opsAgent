"""İş kuyruğu: sıra, hangi iş ne zaman düşer, üstlenme, başarısız görevi kapatma, kiracı yalıtımı."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.auth import Principal
from app.core.errors import ForbiddenError
from app.core.tenancy import set_tenant
from app.models.enums import MessageKind, Priority, Role, RunStatus, TicketStatus
from app.models.tables import AgentRun, PendingAction, Ticket, TicketMessage
from app.services import actions, work_queue

NOW = datetime.now(timezone.utc)


def _board(c) -> dict[tuple, dict]:
    return {(i["kind"], i["id"]): i for i in c.get("/api/v1/queue").json()["data"]["items"]}


def _ticket(db, priority) -> Ticket:
    return db.scalar(select(Ticket).where(Ticket.status == TicketStatus.OPEN, Ticket.priority == priority).order_by(Ticket.id))


def _draft(db, t) -> TicketMessage:
    m = TicketMessage(ticket_id=t.id, kind=MessageKind.DRAFT, author="OpsAgent", body="taslak")
    db.add(m)
    db.flush()
    return m


def _run(db, status=RunStatus.FAILED, **kw) -> AgentRun:
    r = AgentRun(question="Özet çıkar", model="mock", status=status, **kw)
    db.add(r)
    db.flush()
    return r


def test_high_priority_comes_before_an_older_low_one(as_role, db):
    low, high = _draft(db, _ticket(db, Priority.LOW)), _draft(db, _ticket(db, Priority.HIGH))
    low.created_at = NOW - timedelta(days=3)
    db.flush()
    keys = list(_board(as_role("VIEWER")))
    assert keys.index(("draft", str(high.id))) < keys.index(("draft", str(low.id)))


def test_limit_keeps_the_urgent_ones(db):
    low = _ticket(db, Priority.LOW)
    for _ in range(3):
        _draft(db, low)
    _draft(db, _ticket(db, Priority.HIGH))
    assert [i["urgency"] for i in work_queue.items(db, limit=1)] == [0]


def test_decided_action_leaves_the_queue(as_role, db):
    t = _ticket(db, Priority.LOW)
    a = actions.propose(db, _run(db, RunStatus.WAITING_APPROVAL).id, "update_ticket_status",
                        {"ticket_id": t.id, "status": "RESOLVED"}, "çözüldü")
    c = as_role("VIEWER")
    assert _board(c)[("action", str(a.id))]["priority"] == "LOW"
    actions.approve(db, a.id, "onay@example.com")
    assert ("action", str(a.id)) not in _board(c)


def test_external_text_ticket_id_does_not_break_the_list(as_role, db):
    ext = {"server_id": 1, "server": "odeme", "url": "https://a.example/mcp", "tool": "refund"}
    a = PendingAction(run_id=_run(db, RunStatus.WAITING_APPROVAL).id, tool_name="odeme__refund", args={"ticket_id": "metin"},
                      reason="x", external=ext)
    db.add(a)
    db.flush()
    assert _board(as_role("VIEWER"))[("action", str(a.id))]["ticket_id"] is None


def test_failed_run_leaves_when_retried_closed_or_old(as_role, db):
    t = _ticket(db, Priority.LOW)
    retried = _run(db, target_ticket_id=t.id, created_at=NOW - timedelta(hours=2))
    old = _run(db, created_at=NOW - timedelta(days=8))
    closed, stays = _run(db), _run(db)
    c = as_role("AGENT")
    key = lambda r: ("run", str(r.id))  # noqa: E731
    assert {key(retried), key(closed), key(stays)} <= set(_board(c)) and key(old) not in _board(c)
    _run(db, RunStatus.DONE, target_ticket_id=t.id, created_at=NOW)
    assert c.post(f"/api/v1/queue/run/{closed.id}/close").status_code == 200
    left = _board(c)
    assert key(stays) in left and key(retried) not in left and key(closed) not in left
    assert c.post(f"/api/v1/queue/run/{closed.id}/close").status_code == 404
    db.refresh(closed)
    assert closed.status == RunStatus.FAILED  # görev kaydı değişmez


def test_claim_is_exclusive_until_taken_over(as_role, db):
    d = _draft(db, _ticket(db, Priority.LOW))
    url, key = f"/api/v1/queue/draft/{d.id}/claim", ("draft", str(d.id))
    first, second = as_role("AGENT"), as_role("APPROVER")
    assert first.put(url, json={}).status_code == 200 and first.put(url, json={}).status_code == 200
    assert _board(first)[key]["claim"]["mine"] is True
    r = second.put(url, json={})
    assert r.status_code == 409 and _board(first)[key]["claim"]["by"] in r.json()["error"]["message"]
    assert second.delete(url).status_code == 200 and _board(first)[key]["claim"]["mine"]  # başkasınınkini bırakamaz
    assert second.put(url, json={"take_over": True}).status_code == 200
    assert _board(first)[key]["claim"]["mine"] is False
    assert second.delete(url).status_code == 200 and _board(first)[key]["claim"] is None


@pytest.mark.parametrize("ref", ["999999999", "metin", "00000000-0000-0000-0000-000000000000"])
@pytest.mark.parametrize("kind", ["action", "draft", "run"])
def test_unknown_item_cannot_be_claimed(as_role, kind, ref):
    assert as_role("AGENT").put(f"/api/v1/queue/{kind}/{ref}/claim", json={}).status_code == 404


def test_api_key_cannot_claim(db):
    d = _draft(db, _ticket(db, Priority.LOW))
    key = Principal(tenant_id=1, role=Role.APPROVER, user_id=None, api_key_id=1, display="api:x", csrf_token=None)
    with pytest.raises(ForbiddenError):
        work_queue.claim(db, key, "draft", str(d.id))


def test_other_tenant_is_invisible(as_role, db):
    set_tenant(db, 2)
    draft_id = _draft(db, db.scalar(select(Ticket).where(Ticket.status == TicketStatus.OPEN))).id
    set_tenant(db, 1)
    c = as_role("OWNER")
    assert ("draft", str(draft_id)) not in _board(c)
    assert c.put(f"/api/v1/queue/draft/{draft_id}/claim", json={}).status_code == 404


def test_proposals_are_described_without_a_query_each(db):
    from sqlalchemy import event

    from app.models.tables import Customer
    run = _run(db, RunStatus.WAITING_APPROVAL)
    tickets = list(db.scalars(select(Ticket).where(Ticket.status == TicketStatus.OPEN).limit(8)))
    for t in tickets:
        db.add(PendingAction(run_id=run.id, tool_name="update_ticket_status", args={"ticket_id": t.id, "status": "RESOLVED"}, reason="x"))
    for cid in db.scalars(select(Customer.id).limit(8)).all():
        db.add(PendingAction(run_id=run.id, tool_name="change_customer_plan", args={"customer_id": cid, "plan_code": "PRO"}, reason="x"))
    db.commit()
    db.expunge_all()
    reads = []
    listen = lambda conn, cur, sql, *a: reads.append(sql) if sql.lstrip().startswith("SELECT") else None  # noqa: E731
    event.listen(db.bind, "before_cursor_execute", listen)
    try:
        rows = work_queue.items(db, runs=False)
    finally:
        event.remove(db.bind, "before_cursor_execute", listen)
    assert sum(r["kind"] == "action" and "→" in r["detail"] for r in rows) == 16 and len(reads) <= 4
