"""Denetim kaydı (Aşama 1c): kim, ne zaman, neyi değiştirdi; salt-eklenir, kiracıya göre yalıtılmış."""
import pytest
from sqlalchemy import text

from sqlalchemy import func, select

from app import admin
from app.core.errors import InvalidTransitionError
from app.core.tenancy import set_tenant
from app.models.enums import Priority, Role, TicketStatus
from app.models.tables import AgentRun, Article, DocChunk, TicketMessage
from app.services import actions, audit, auth, docs, tickets

COOKIE = "__Host-opsagent_session"


def test_app_role_append_only(owner_conn):
    def has(p):
        return owner_conn.scalar(text("SELECT has_table_privilege('opsagent_app', 'audit_events', :p)"), {"p": p})
    assert has("INSERT") and has("SELECT") and not has("UPDATE") and not has("DELETE")


def test_record_uses_actor_and_tenant(db):
    audit.set_actor(db, "onay@example.com", 7)
    e = audit.record(db, audit.TICKET_UPDATED, "ticket", 5, {"status": "OPEN"}, {"status": "RESOLVED"})
    assert (e.actor, e.actor_user_id, e.tenant_id, e.target_id) == ("onay@example.com", 7, 1, "5")
    assert (e.before, e.after) == ({"status": "OPEN"}, {"status": "RESOLVED"})


def test_record_without_actor_is_system(db):
    assert audit.record(db, audit.TICKET_UPDATED, "ticket", 5).actor == "system"


def test_history_in_order(db):
    audit.record(db, audit.TICKET_UPDATED, "ticket", 5, after={"n": 1})
    audit.record(db, audit.TICKET_UPDATED, "ticket", 5, after={"n": 2})
    audit.record(db, audit.TICKET_UPDATED, "ticket", 6, after={"n": 3})
    assert [e.after["n"] for e in audit.history(db, "ticket", 5)] == [1, 2]


def test_other_tenant_events_invisible(db):
    audit.record(db, audit.TICKET_UPDATED, "ticket", 5)
    set_tenant(db, 2)
    assert audit.history(db, "ticket", 5) == []


def _open_ticket(db):
    return tickets.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]


def _login(anon_client, db, email="temsilci@example.com"):
    user = auth.active_user(db, email)
    token, session = auth.create_session(db, user, "127.0.0.1", "pytest")
    anon_client.cookies.set(COOKIE, token)
    return session.csrf_token


def test_panel_request_sets_actor(anon_client, db):
    t = _open_ticket(db)
    csrf = _login(anon_client, db)
    r = anon_client.patch(f"/api/v1/tickets/{t.id}", json={"status": "IN_PROGRESS"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    e = audit.history(db, "ticket", t.id)[-1]
    assert (e.action, e.actor) == (audit.TICKET_UPDATED, "temsilci@example.com")
    assert (e.before, e.after) == ({"status": "OPEN"}, {"status": "IN_PROGRESS"})


def test_unchanged_ticket_not_recorded(db):
    t = _open_ticket(db)
    tickets.update_ticket(db, t.id, status=TicketStatus.OPEN)
    assert audit.history(db, "ticket", t.id) == []


def test_failed_transition_leaves_no_audit(db):  # Review Focus 3
    t = tickets.search_tickets(db, status=TicketStatus.RESOLVED, limit=1)[0]
    with pytest.raises(InvalidTransitionError):
        tickets.update_ticket(db, t.id, status=TicketStatus.OPEN, priority=Priority.LOW)
    assert audit.history(db, "ticket", t.id) == []


def test_note_author_from_session(client, db):
    r = client.post("/api/v1/tickets/1/messages", json={"kind": "INTERNAL_NOTE", "author": "Sahte", "body": "kim yazdı"})
    assert r.status_code == 201
    m = db.scalars(select(TicketMessage).where(TicketMessage.body == "kim yazdı")).one()
    assert m.author == "sahip@example.com"
    e = audit.history(db, "message", m.id)[0]
    assert (e.action, e.actor, e.after["kind"]) == (audit.MESSAGE_ADDED, "sahip@example.com", "INTERNAL_NOTE")


def test_api_message_author_from_key(anon_client, db, as_owner):
    with as_owner() as s:
        key = admin.create_api_key(s, "defterix", "entegrasyon", Role.AGENT)
    r = anon_client.post("/api/v1/tickets/1/messages", headers={"Authorization": f"Bearer {key}"},
                         json={"kind": "INTERNAL_NOTE", "author": "Sahte", "body": "api notu"})
    assert r.status_code == 201 and r.json()["data"]["author"] == "api:entegrasyon"


def _proposal(db):
    run = AgentRun(question="test", model="test")
    db.add(run)
    db.flush()
    return actions.propose(db, run.id, "update_ticket_status",
                           {"ticket_id": _open_ticket(db).id, "status": "RESOLVED"}, "teyit")


def test_approve_recorded(db):
    a = _proposal(db)
    audit.set_actor(db, "onay@example.com")
    actions.approve(db, a.id, decided_by="onay@example.com")
    e = audit.history(db, "action", a.id)[-1]
    assert (e.action, e.before, e.after) == (audit.ACTION_APPROVED, {"status": "PENDING"},
                                              {"status": "EXECUTED", "tool": a.tool_name, "args": a.args})
    # Onaylanan işlemin kendisi de (talep durumu) aynı kişiyle kayıtta.
    assert audit.history(db, "ticket", a.args["ticket_id"])[-1].actor == "onay@example.com"


def test_reject_recorded_with_note(db):
    a = _proposal(db)
    actions.reject(db, a.id, decided_by="onay@example.com", note="gerek yok")
    e = audit.history(db, "action", a.id)[-1]
    assert (e.action, e.after) == (audit.ACTION_REJECTED, {"status": "REJECTED", "note": "gerek yok",
                                                                "tool": a.tool_name, "args": a.args})


def test_article_update_recorded(client, db):
    r = client.put("/api/v1/articles/1", json={"title": "Yeni Başlık", "slug": "yeni-baslik", "kind": "HELP",
                                              "status": "PUBLISHED", "body": "Gövde metni " * 10})
    assert r.status_code == 200
    e = audit.history(db, "article", 1)[-1]
    assert e.action == audit.ARTICLE_UPDATED and e.after["title"] == "Yeni Başlık" and e.before["title"] != "Yeni Başlık"


def test_admin_add_user_recorded(as_owner):
    with as_owner() as s:
        assert admin.main(["user", "add", "--email", "yeni@example.com", "--name", "Yeni", "--tenant", "defterix",
                           "--role", "AGENT"], s) == 0
        set_tenant(s, 1)
        events = audit.history(s, "user", "yeni@example.com")
    assert [(e.action, e.actor, e.after) for e in events] == [(audit.MEMBER_ADDED, "cli", {"role": "AGENT"})]


def test_plan_change_recorded(db):  # final review I-3
    from app.services import customers
    _, plan = customers.get_customer_with_plan(db, 1)
    target = "PRO" if plan.code != "PRO" else "STARTER"
    audit.set_actor(db, "onay@example.com")
    customers.change_plan(db, 1, target, changed_by="onay@example.com", reason="müşteri istedi")
    e = audit.history(db, "customer", 1)[-1]
    assert (e.action, e.actor, e.before, e.after) == (audit.CUSTOMER_PLAN_CHANGED, "onay@example.com",
                                                      {"plan": plan.code}, {"plan": target, "reason": "müşteri istedi"})


def test_article_delete_recorded_and_chunks_gone(as_role, db):
    a = db.get(Article, 1)
    title, body = a.title, a.body
    assert docs.reindex_article(db, a) > 0
    assert as_role(Role.AGENT).delete("/api/v1/articles/1").status_code == 403
    c = as_role(Role.APPROVER)
    assert c.delete("/api/v1/articles/1").status_code == 200
    assert c.get("/api/v1/articles/1").status_code == 404
    assert db.scalar(select(func.count()).select_from(DocChunk).where(DocChunk.article_id == 1)) == 0
    e = audit.history(db, "article", 1)[-1]
    assert (e.action, e.before["title"], e.before["body"], e.after) == (audit.ARTICLE_DELETED, title, body, None)
    assert c.delete("/api/v1/articles/1").status_code == 404  # ikinci silme ikinci kayıt yazmaz
    assert [x.action for x in audit.history(db, "article", 1)].count(audit.ARTICLE_DELETED) == 1


def test_crawled_article_cannot_be_deleted(as_role, db):
    """Sonraki tarama onu yayında olarak geri getirirdi."""
    a = Article(slug="taranan", title="Taranan", body="x", kind="HELP", status="DRAFT", source="CRAWL", source_url="https://a.example/x")
    db.add(a)
    db.flush()
    assert as_role(Role.OWNER).delete(f"/api/v1/articles/{a.id}").status_code == 409
    assert audit.history(db, "article", a.id) == []
