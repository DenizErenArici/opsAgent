"""İzlenebilirlik (A, DECISIONS #64): aynı mesajdaki ayrı istekler run'da madde madde; her madde
kaynakla cevaplandı mı. Liste modele gösterilmez (çok istekli sette görev 0,42 → 0,00). Bölme kuralı app/rag/decompose.py."""
import pytest

from app.agent.adapters.base import ModelReply, ToolCall
from app.agent.adapters.mock import MockModel
from app.api.v1.agent import run_out
from app.models.enums import TicketStatus
from app.services import agent_runs, docs
from app.services import tickets as tickets_service


@pytest.fixture
def db(db):
    docs.reindex_all(db)  # test DB'sinde parça yok: search_docs boş döner (test_docs ile aynı)
    return db


MULTI = "İade Politikası iade talep nasıl yapılır? Ayrıca Abonelik Ödeme Yöntemleri havale kabul ediliyor mu?"


def _user_prompt(model: MockModel) -> str:
    return next(m["content"] for m in model.calls[0] if m["role"] == "user")


def test_multi_request_saved_but_not_listed_to_model(db):
    model = MockModel([ModelReply(text="tamam")])
    run = agent_runs.start_run(db, MULTI, model)
    assert "ayrı istek" not in _user_prompt(model)  # liste istemde cevabı bozdu (DECISIONS #64)
    assert [(r["no"], r["text"]) for r in run.requests] == [
        (1, "İade Politikası iade talep nasıl yapılır"), (2, "Abonelik Ödeme Yöntemleri havale kabul ediliyor mu")]


def test_single_request_task_unchanged(db):
    model = MockModel([ModelReply(text="tamam")])
    run = agent_runs.start_run(db, "Pro planın aylık fiyatı ne kadar?", model)
    assert "ayrı istek" not in _user_prompt(model) and run.requests is None
    assert run_out(db, run).requests == []


def test_request_cited_or_missing(db):
    model = MockModel([
        ModelReply(tool_calls=[ToolCall("search_docs", {"query": "iade talep"})]),
        ModelReply(text="İade 14 gün içinde istenir. [Kaynak: İade Politikası §1]"),
    ])
    out = run_out(db, agent_runs.start_run(db, MULTI, model))
    first, second = out.requests
    assert first.cited == ["İade Politikası §1"]
    assert second.cited == []  # panel "kaynak yok, kontrol et" der


def test_ticket_bound_run_takes_requests_from_customer_text(db):
    """Widget run'ı: görev "Talep #N için taslak" der, istekler talebin müşteri mesajından gelir."""
    from app.models.enums import MessageKind
    from app.models.tables import TicketMessage
    t = tickets_service.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]
    db.add(TicketMessage(ticket_id=t.id, kind=MessageKind.CUSTOMER, author="Müşteri", body=MULTI))
    db.flush()
    db.expire(t, ["messages"])
    run = agent_runs._new_run(db, f"Talep #{t.id} için müşteriye cevap taslağı hazırla.", "MockModel")
    run.target_ticket_id = t.id
    model = MockModel([ModelReply(text="tamam")])
    run = agent_runs._execute(db, run, run.question, model, max_steps=3)
    assert [r["no"] for r in run.requests] == [1, 2]
    assert run.requests[1]["text"] == "Abonelik Ödeme Yöntemleri havale kabul ediliyor mu"
