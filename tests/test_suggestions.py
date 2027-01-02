"""Görev kutusundaki silik öneri: açık işlerden kuralla seçilir, model çağrılmaz (DECISIONS #72)."""
import pytest

from app.models.enums import MessageKind, Priority, TicketCategory, TicketStatus
from app.models.tables import AgentRun, PendingAction, Ticket, TicketMessage
from app.services.suggestions import suggestions


@pytest.fixture
def make(db):
    """Seed taleplerini kapatır; döndürdüğü fonksiyon yeni talep açar."""
    db.query(Ticket).update({"status": TicketStatus.RESOLVED})

    def _make(status="OPEN", priority="MEDIUM", category="BILLING", kinds=()):
        t = Ticket(customer_id=1, subject="GİZLİ KONU", body="GİZLİ GÖVDE", status=TicketStatus(status),
                   priority=Priority(priority), category=TicketCategory(category))
        db.add(t)
        db.flush()
        for k in kinds:
            db.add(TicketMessage(ticket_id=t.id, kind=MessageKind(k), author="x", body="y"))
            db.flush()
        return t
    return _make


def _got(db):
    return [(x["kind"], x["ticket_id"]) for x in suggestions(db)]


def test_nothing_open_means_no_suggestion(db, make):
    assert suggestions(db) == []


def test_most_urgent_unanswered_ticket_first(db, make):
    make(priority="LOW")
    old, _ = make(priority="HIGH"), make(priority="HIGH")
    make(priority="HIGH", kinds=["DRAFT"])
    make(priority="HIGH", kinds=["REPLY"])
    assert _got(db) == [("draft", old.id)]
    assert suggestions(db)[0]["priority"] == "HIGH"


def test_customer_reply_on_waiting_ticket_comes_before_drafts(db, make):
    d = make(priority="HIGH")
    replied = make(status="WAITING", kinds=["REPLY", "CUSTOMER"])
    make(status="WAITING", kinds=["CUSTOMER", "REPLY"])  # sıra müşteride
    assert _got(db) == [("status", replied.id), ("draft", d.id)]


def test_uncategorized_ticket_and_one_suggestion_per_ticket(db, make):
    a = make(category="OTHER", priority="HIGH")
    b = make(category="OTHER", kinds=["DRAFT"])
    assert _got(db) == [("draft", a.id), ("category", b.id)]


@pytest.mark.parametrize("busy", ["run", "action"])
def test_ticket_already_being_worked_on_is_skipped(db, make, busy):
    t = make(priority="HIGH")
    run = AgentRun(question="q", model="m", target_ticket_id=t.id if busy == "run" else None)
    db.add(run)
    db.flush()
    if busy == "action":
        db.add(PendingAction(run_id=run.id, tool_name="update_ticket_status", reason="r",
                             args={"ticket_id": t.id, "status": "RESOLVED"}))
        db.flush()
    assert _got(db) == []


def test_api_returns_no_customer_text(client, db, make):
    # Talep metni öneriye girmez: müşteri, çalışanın kutusuna talimat yazdıramaz.
    t = make(priority="HIGH")
    r = client.get("/api/v1/agent/suggestions")
    assert r.json()["data"] == [{"kind": "draft", "ticket_id": t.id, "priority": "HIGH"}]
    assert "GİZLİ" not in r.text


def test_category_is_not_suggested_again_after_a_run_on_that_ticket(db, make):
    # Ajan "OTHER doğru" deyip öneri açmayabilir (gerçek modelle görüldü); aynı öneri sonsuza dek dönmesin.
    t = make(category="OTHER", kinds=["DRAFT"])
    assert _got(db) == [("category", t.id)]
    db.add(AgentRun(question="q", model="m", status="DONE", target_ticket_id=t.id))
    db.flush()
    assert _got(db) == []


def test_first_message_is_not_a_reply(db, make):
    # WAITING ama ekip hiç cevap yazmamış: "müşteri yanıt verdi" yanlış olur, iş taslaktır.
    t = make(status="WAITING", kinds=["CUSTOMER"])
    assert _got(db) == [("draft", t.id)]


@pytest.mark.parametrize("number", ["DKN-1", True, 2**40, None, [1]])
def test_external_ticket_id_that_is_not_ours_does_not_break_the_box(db, make, number):
    t = make(priority="HIGH")
    run = AgentRun(question="q", model="m")
    db.add(run)
    db.flush()
    db.add(PendingAction(run_id=run.id, tool_name="odeme__refund", args={"ticket_id": number}, reason="r", external={"server": "x"}))
    db.flush()
    assert _got(db) == [("draft", t.id)]
