"""Zil: kim neyi görür, okunmuş işareti, kayıt değişince bildirimin düşmesi."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text

from app.models.enums import ActionStatus, MessageKind, Priority, RunStatus, TicketStatus
from app.models.tables import AgentRun, Membership, PendingAction, Ticket, TicketMessage
from app.services import tickets

NOW = datetime.now(timezone.utc)


def _feed(c):
    return c.get("/api/v1/notifications").json()["data"]


def _kinds(c):
    return {i["kind"] for i in _feed(c)["items"]}


def _user(db, as_role, role):
    return as_role(role).get("/api/v1/me").json()["data"]["user_id"]


def _open_ticket(db) -> Ticket:
    return db.scalar(select(Ticket).where(Ticket.status == TicketStatus.OPEN, Ticket.priority != Priority.HIGH)
                     .order_by(Ticket.id))


def test_high_priority_goes_to_everyone_but_the_one_who_set_it(as_role, db):
    t = _open_ticket(db)
    assert as_role("AGENT").patch(f"/api/v1/tickets/{t.id}", json={"priority": "HIGH"}).status_code == 200
    viewer = _feed(as_role("VIEWER"))
    assert [(i["kind"], i["ticket_id"], i["title"]) for i in viewer["items"]] == [("HIGH", t.id, t.subject)]
    assert viewer["unread"] == 1
    assert "HIGH" not in _kinds(as_role("AGENT"))
    tickets.update_ticket(db, t.id, status=TicketStatus.RESOLVED)  # kapandı: zilden düşer
    assert "HIGH" not in _kinds(as_role("VIEWER"))


def test_approvals_only_for_approvers_and_own_runs_only_for_starter(as_role, db):
    agent = _user(db, as_role, "AGENT")
    t = _open_ticket(db)
    done = AgentRun(question="Özet çıkar", model="mock", status=RunStatus.DONE, started_by_user_id=agent, finished_at=NOW)
    wait = AgentRun(question="Öner", model="mock", status=RunStatus.WAITING_APPROVAL, target_ticket_id=t.id)
    db.add_all([done, wait])
    db.flush()
    ext = {"server_id": 1, "server": "odeme", "url": "https://a.example/mcp", "tool": "refund"}
    db.add_all([PendingAction(run_id=wait.id, tool_name="odeme__refund", args={"ticket_id": "metin"}, reason="x", external=ext),
                PendingAction(run_id=wait.id, tool_name="odeme__refund", args={}, reason="x", external=ext, status=ActionStatus.UNKNOWN),
                TicketMessage(ticket_id=t.id, kind=MessageKind.DRAFT, author="OpsAgent", body="taslak")])
    db.flush()
    assert _kinds(as_role("AGENT")) == {"RUN_DONE"}
    assert _kinds(as_role("APPROVER")) >= {"APPROVAL", "UNKNOWN", "DRAFT"} and "RUN_DONE" not in _kinds(as_role("APPROVER"))
    assert as_role("APPROVER").get("/api/v1/overview").status_code == 200  # metin ticket_id genel bakışı düşürmez


def test_seen_marks_only_what_was_on_screen_and_only_for_me(as_role, db):
    t = _open_ticket(db)
    tickets.update_ticket(db, t.id, priority=Priority.HIGH)
    c, other = as_role("VIEWER"), as_role("APPROVER")
    top = _feed(c)["items"][0]["at"]
    assert c.post("/api/v1/notifications/seen", json={"until": "2020-01-01T00:00:00Z"}).status_code == 200
    assert _feed(c)["unread"] == 1  # eski an: yeni bildirim okunmuş sayılmaz
    assert c.post("/api/v1/notifications/seen", json={"until": top}).status_code == 200
    assert _feed(c)["unread"] == 0 and _feed(c)["items"]  # listede kalır
    assert _feed(other)["unread"] >= 1
    c.post("/api/v1/notifications/seen", json={"until": (NOW + timedelta(days=30)).isoformat()})
    me = _user(db, as_role, "VIEWER")
    seen = db.scalar(select(Membership.notifications_seen_at).where(Membership.user_id == me, Membership.tenant_id == 1))
    assert seen <= datetime.now(timezone.utc)  # ileri tarih kabul edilmez: gelecekteki bildirimler susmaz
    assert c.post("/api/v1/notifications/seen", json={"until": "2026-01-01T00:00:00"}).status_code == 422


def test_app_role_can_write_only_the_seen_column(owner_conn):
    def may(col):
        return owner_conn.scalar(text("SELECT has_column_privilege('opsagent_app', 'memberships', :c, 'UPDATE')"), {"c": col})
    assert may("notifications_seen_at") and not may("role") and not may("tenant_id")


def test_other_tenant_is_invisible(as_role, db):
    from app.core.tenancy import set_tenant
    set_tenant(db, 2)
    t = _open_ticket(db)
    tickets.update_ticket(db, t.id, priority=Priority.HIGH)
    set_tenant(db, 1)
    assert t.id not in {i["ticket_id"] for i in _feed(as_role("OWNER"))["items"]}


def test_owner_sees_webhook_off_and_failed_crawl(as_role, db):
    from app.models.tables import CrawlSource
    from app.services import audit
    audit.set_actor(db, "OpsAgent")
    audit.record(db, audit.WEBHOOK_UPDATED, "webhook", 1, {"active": True}, {"active": False, "url": "https://a.example/h"})
    db.add(CrawlSource(start_url="https://help.example.com/", last_status="FAILED", last_finished_at=NOW))
    db.flush()
    assert _kinds(as_role("OWNER")) >= {"WEBHOOK_OFF", "CRAWL_FAILED"}
    assert not _kinds(as_role("APPROVER")) & {"WEBHOOK_OFF", "CRAWL_FAILED"}
