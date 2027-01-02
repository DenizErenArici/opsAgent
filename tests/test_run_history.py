"""Görev geçmişi (Aşama 1c Task 4): kim başlattı, kim karar verdi, "benim görevlerim"."""
import uuid

from app import admin
from app.models.enums import Role, TicketStatus
from app.models.tables import AgentRun
from app.services import actions, agent_runs, tickets


def _start(c, question="Açık talepleri listele"):
    r = c.post("/api/v1/agent/runs", json={"question": question})
    assert r.status_code == 200
    return r.json()["data"]["id"]


def _list(c, **params) -> list[dict]:
    return c.get("/api/v1/agent/runs", params=params).json()["data"]


def test_run_records_starter(as_role, db):
    run_id = _start(as_role("AGENT"))
    run = db.get(AgentRun, uuid.UUID(run_id))
    assert run.started_by == "temsilci@example.com" and run.started_by_user_id is not None


def test_mine_filter(as_role):
    _start(as_role("AGENT"), "temsilcinin görevi")
    _start(as_role("APPROVER"), "onaylayanın görevi")
    c = as_role("AGENT")
    assert [r["question"] for r in _list(c, mine=True)] == ["temsilcinin görevi"]
    assert {(r["question"], r["started_by"]) for r in _list(c)} == {
        ("temsilcinin görevi", "temsilci@example.com"), ("onaylayanın görevi", "onay@example.com")}


def test_api_run_records_key(anon_client, as_owner, db):
    with as_owner() as s:
        key = admin.create_api_key(s, "defterix", "entegrasyon", Role.AGENT)
    r = anon_client.post("/api/v1/agent/runs", json={"question": "api görevi"},
                         headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 200 and r.json()["data"]["started_by"] == "api:entegrasyon"
    assert db.get(AgentRun, uuid.UUID(r.json()["data"]["id"])).started_by_user_id is None


def test_mine_excludes_api_runs(as_role, db):  # Review Focus 4
    agent_runs.create_run(db, "api görevi", "api:entegrasyon", None)
    assert len(_list(as_role("VIEWER"))) == 1
    for role in ("VIEWER", "AGENT", "APPROVER", "OWNER"):
        assert _list(as_role(role), mine=True) == []


def test_list_shows_decider(as_role, db):
    run_id = uuid.UUID(_start(as_role("AGENT")))
    t = tickets.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]
    a = actions.propose(db, run_id, "update_ticket_status", {"ticket_id": t.id, "status": "RESOLVED"}, "teyit")
    actions.approve(db, a.id, decided_by="onay@example.com")
    ((d,),) = [r["decisions"] for r in _list(as_role("VIEWER"))]
    assert (d["decided_by"], d["status"]) == ("onay@example.com", "EXECUTED")
