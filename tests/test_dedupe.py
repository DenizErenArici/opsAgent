"""Aşama 5b Task 6: aynı müşterinin yakın zamandaki açık talebine benzeyen gönderim birleştirilir."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models.enums import SubmissionStatus, TicketChannel, TicketStatus
from app.models.tables import AgentRun, Customer, Ticket, TicketMessage, WidgetSubmission
from app.services import dedupe, intake

NOW = datetime.now(timezone.utc)
PAIRS = Path(__file__).parent.parent / "eval" / "data" / "duplicate_pairs.json"


def _submit(db, email, subject="Fatura iki kez kesildi", body="Bu ay faturam iki kez kesildi, iade istiyorum."):
    intake.submit(db, intake.SubmissionIn(email=email, contact_name="Ayşe", company_name="Ltd", subject=subject,
                                          body=body, category="BILLING",
                                          stamp=intake.form_stamp(NOW - timedelta(seconds=10))),
                  ip="1.2.3.4", tenant_slug="defterix", now=NOW)


@pytest.fixture
def known(db) -> Customer:
    return db.scalars(select(Customer).order_by(Customer.id)).first()


def _widget_tickets(db) -> list[Ticket]:
    return db.scalars(select(Ticket).where(Ticket.channel == TicketChannel.WIDGET)).all()


def _runs(db) -> int:
    return db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.started_by == "widget"))


def test_same_text_merges(db, mailer, known):
    _submit(db, known.email)
    _submit(db, known.email)
    (t,) = _widget_tickets(db)
    assert _runs(db) == 1
    subs = db.scalars(select(WidgetSubmission).order_by(WidgetSubmission.created_at)).all()
    assert [s.status for s in subs].count(SubmissionStatus.MERGED) == 1
    assert all(s.ticket_id == t.id for s in subs)
    # ilk metin (accept) + birleştirilen ikinci gönderim
    assert db.scalar(select(func.count()).select_from(TicketMessage).where(TicketMessage.ticket_id == t.id)) == 2
    assert "güncellendi" in mailer.sent[-1][1] and f"#{t.id}" in mailer.sent[-1][1]


def test_different_text_new_ticket(db, mailer, known):
    _submit(db, known.email)
    _submit(db, known.email, subject="Entegrasyon hatası", body="Banka entegrasyonu ERR-2210 veriyor, senkron olmuyor.")
    assert len(_widget_tickets(db)) == 2 and _runs(db) == 2


@pytest.mark.parametrize("change", ["old", "resolved"])
def test_old_or_closed_ticket_not_merged(db, mailer, known, change):
    _submit(db, known.email)
    (t,) = _widget_tickets(db)
    if change == "old":
        t.created_at = NOW - timedelta(days=8)
    else:
        t.status = TicketStatus.RESOLVED
    db.flush()
    _submit(db, known.email)
    assert len(_widget_tickets(db)) == 2


def test_other_customer_not_merged(db, mailer):
    a, b = db.scalars(select(Customer).order_by(Customer.id).limit(2)).all()
    _submit(db, a.email)
    _submit(db, b.email)
    assert len(_widget_tickets(db)) == 2


def test_dedupe_embedder_error_still_accepts(db, mailer, known, monkeypatch):
    _submit(db, known.email)

    class Broken:
        name = "broken"

        def embed_documents(self, texts):
            raise ConnectionError("ollama kapalı")
    monkeypatch.setattr(dedupe, "get_embedder", lambda: Broken())
    _submit(db, known.email)
    assert len(_widget_tickets(db)) == 2


def test_pairs_file_shape():
    pairs = json.loads(PAIRS.read_text(encoding="utf-8"))
    assert len(pairs) >= 40
    assert all({"a", "b", "same"} <= set(p) and isinstance(p["same"], bool) for p in pairs)
    assert sum(p["same"] for p in pairs) >= 15 and sum(not p["same"] for p in pairs) >= 15
