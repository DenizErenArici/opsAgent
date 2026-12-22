"""Görev geçmişi (Aşama 1c Task 4): kim başlattı, kim karar verdi, "benim görevlerim"."""
import uuid

from sqlalchemy import event

from app import admin
from app.models.enums import Role, TicketStatus
from app.models.tables import AgentRun
from app.services import actions, agent_runs, tickets


def _start(c, question="Açık talepleri listele"):
    r = c.post("/agent/runs", data={"question": question}, follow_redirects=False)
    assert r.status_code == 303
    return r.headers["location"].rsplit("/", 1)[1]


def test_run_records_starter(as_role, db):
    run_id = _start(as_role("AGENT"))
    run = db.get(AgentRun, uuid.UUID(run_id))
    assert run.started_by == "temsilci@example.com" and run.started_by_user_id is not None


def test_mine_filter(as_role):
    _start(as_role("AGENT"), "temsilcinin görevi")
    _start(as_role("APPROVER"), "onaylayanın görevi")
    page = as_role("AGENT").get("/agent", params={"mine": "1"}).text
    assert "temsilcinin görevi" in page and "onaylayanın görevi" not in page
    page = as_role("AGENT").get("/agent").text
    assert "temsilcinin görevi" in page and "onaylayanın görevi" in page and "onay@example.com" in page


def test_api_run_records_key(anon_client, as_owner, db):
    with as_owner() as s:
        key = admin.create_api_key(s, "defterix", "entegrasyon", Role.AGENT)
    r = anon_client.post("/api/v1/agent/runs", json={"question": "api görevi"},
                         headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 200 and r.json()["data"]["started_by"] == "api:entegrasyon"
    assert db.get(AgentRun, uuid.UUID(r.json()["data"]["id"])).started_by_user_id is None


def test_mine_excludes_api_runs(as_role, db):  # Review Focus 4
    agent_runs.create_run(db, "api görevi", "api:entegrasyon", None)
    assert "api görevi" in as_role("VIEWER").get("/agent").text
    for role in ("VIEWER", "AGENT", "APPROVER", "OWNER"):
        assert "api görevi" not in as_role(role).get("/agent", params={"mine": "1"}).text


def test_list_shows_decider(as_role, db):
    run_id = uuid.UUID(_start(as_role("AGENT")))
    t = tickets.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]
    a = actions.propose(db, run_id, "update_ticket_status", {"ticket_id": t.id, "status": "RESOLVED"}, "teyit")
    actions.approve(db, a.id, decided_by="onay@example.com")
    page = as_role("VIEWER").get("/agent").text
    assert "onay@example.com onayladı" in page


def test_recent_runs_query_count(db):
    for i in range(10):
        run = agent_runs.create_run(db, f"görev {i}", started_by="x@example.com", user_id=None)
        t = tickets.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]
        a = actions.propose(db, run.id, "update_ticket_status", {"ticket_id": t.id, "status": "RESOLVED"}, "r")
        actions.reject(db, a.id, decided_by="onay@example.com", note="hayır")
    selects = []

    def count(conn, cursor, statement, *args):
        if statement.lstrip().upper().startswith("SELECT"):
            selects.append(statement)
    event.listen(db.bind, "before_cursor_execute", count)
    try:
        rows = agent_runs.recent_runs(db, limit=10)
    finally:
        event.remove(db.bind, "before_cursor_execute", count)
    assert len(rows) == 10 and all(len(decisions) == 1 for _, decisions in rows)
    assert len(selects) <= 2
