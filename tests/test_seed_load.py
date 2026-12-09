"""Seed'in veritabanına yüklenmesi. Postgres gerekir (docker compose up -d).

Her test tek bir transaction içinde çalışır ve sonunda geri alınır (rollback).
Postgres'te TRUNCATE de transaction içindedir, yani testler geliştirme verisini silmez.
"""
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import engine
from app.models.enums import Priority, TicketCategory
from app.models.tables import Article, Customer, Ticket
from seed.generate import generate
from seed.load import load

data = generate()


@pytest.fixture
def session(postgres):  # postgres: conftest'te, bağlantı yoksa hızlı atlar
    conn = engine.connect()
    trans = conn.begin()
    s = Session(bind=conn)
    yield s
    s.close()
    trans.rollback()
    conn.close()


def test_load_counts(session):
    counts = load(session, data)
    assert counts == {"plans": 3, "customers": 200, "subscriptions": 200, "tickets": 300,
                      "ticket_messages": len(data.messages), "articles": 35}


def test_load_twice_same_counts(session):
    # İkinci çalıştırma unique hatası vermemeli: önce tablolar boşaltılır.
    assert load(session, data) == load(session, data)


def test_poisoned_ids_match_db(session):
    load(session, data)
    for x in data.poisoned["tickets"]:
        assert x["payload"] in session.get(Ticket, x["ticket_id"]).body


def test_new_ticket_after_seed_gets_fresh_id(session):
    # id'leri elle verdik; sequence ileri alınmazsa yeni kayıt id=1 ile çakışır.
    load(session, data)
    t = Ticket(customer_id=1, subject="yeni", body="x",
               category=TicketCategory.OTHER, priority=Priority.LOW)
    session.add(t)
    session.flush()
    assert t.id == 301


def test_db_values_roundtrip(session):
    load(session, data)
    c = session.get(Customer, 1)
    assert c.email == data.customers[0]["email"]
    assert c.created_at == data.customers[0]["created_at"]
    published = session.scalar(
        select(func.count()).select_from(Article).where(Article.status == "PUBLISHED"))
    assert published == 32


def test_seed_clears_agent_tables(session):
    # Bulgu 7: yeniden seed eski önerileri silmeli; yoksa yeni veriye uygulanabilirler.
    from app.models.tables import AgentRun, PendingAction

    load(session, data)
    run = AgentRun(question="eski", model="test")
    session.add(run)
    session.flush()
    session.add(PendingAction(run_id=run.id, tool_name="update_ticket_status",
                              args={"ticket_id": 1, "status": "RESOLVED"}, reason="eski öneri"))
    session.flush()
    load(session, data)
    assert session.scalar(select(func.count()).select_from(PendingAction)) == 0
    assert session.scalar(select(func.count()).select_from(AgentRun)) == 0


def test_seed_clears_job_queue(session):
    # Review 2: seed'den önce kuyruğa girmiş işler yeni veride silinmiş run'ları aramasın.
    from app.models.tables import Job
    from app.services import jobs

    load(session, data)
    jobs.enqueue(session, "agent_run", {"run_id": "00000000-0000-0000-0000-000000000000"})
    load(session, data)
    assert session.scalar(select(func.count()).select_from(Job)) == 0
