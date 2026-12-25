"""Aşama 5b Task 2: widget kabul servisi (bal küpü, imzalı süre, hız sınırları, bilinen/tanınmayan e-posta)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core.errors import InvalidInputError, TooManyRequestsError
from app.models.enums import SubmissionStatus, TicketChannel
from app.models.tables import AgentRun, Customer, Job, Ticket, WidgetSubmission
from app.services import intake

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)


def _data(email: str, **kw) -> intake.SubmissionIn:
    base = dict(email=email, contact_name="Ayşe Yılmaz", company_name="Yeni Ltd", subject="Fatura sorunu",
                body="Faturam iki kez kesildi.", category="BILLING", honeypot="",
                stamp=intake.form_stamp(NOW - timedelta(seconds=10)))
    return intake.SubmissionIn(**{**base, **kw})


def _submit(db, email, ip="1.2.3.4", **kw):
    intake.submit(db, _data(email, **kw), ip=ip, tenant_slug="defterix", now=NOW)


def _count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


@pytest.fixture
def known(db) -> Customer:
    return db.scalars(select(Customer).order_by(Customer.id)).first()


def test_known_customer_opens_ticket_and_run(db, mailer, known):
    tickets, runs = _count(db, Ticket), _count(db, AgentRun)
    _submit(db, known.email.upper())  # büyük harf de aynı müşteri
    t = db.scalars(select(Ticket).where(Ticket.channel == TicketChannel.WIDGET)).one()
    assert t.customer_id == known.id and _count(db, Ticket) == tickets + 1
    assert t.access_hash and len(t.access_hash) == 64
    run = db.scalars(select(AgentRun).where(AgentRun.started_by == "widget")).one()
    assert _count(db, AgentRun) == runs + 1
    assert f"#{t.id}" in run.question
    assert db.scalar(select(func.count()).select_from(Job).where(Job.kind == "agent_run")) >= 1
    sub = db.scalars(select(WidgetSubmission)).one()
    assert sub.status == SubmissionStatus.ACCEPTED and sub.ticket_id == t.id
    assert len(mailer.sent) == 1 and "/t/defterix/" in mailer.sent[0][2]


def test_unknown_email_sends_verification_only(db, mailer):
    tickets = _count(db, Ticket)
    _submit(db, "yeni@example.com")
    assert _count(db, Ticket) == tickets
    sub = db.scalars(select(WidgetSubmission)).one()
    assert sub.status == SubmissionStatus.UNVERIFIED and len(sub.token_hash) == 64
    assert len(mailer.sent) == 1 and "/w/defterix/verify/" in mailer.sent[0][2]


@pytest.mark.parametrize("kw", [
    {"honeypot": "http://spam.example"},
    {"stamp": intake.form_stamp(NOW - timedelta(seconds=1))},  # 3 sn'den hızlı
    {"stamp": intake.form_stamp(NOW - timedelta(seconds=10))[:-1] + "0"},  # imza bozuk
    {"stamp": "çöp"},
])
def test_bot_signals_write_nothing(db, mailer, kw):
    _submit(db, "yeni@example.com", **kw)
    assert _count(db, WidgetSubmission) == 0 and mailer.sent == []


def test_ip_limit_sixth_rejected(db, mailer):
    for i in range(5):
        _submit(db, f"k{i}@example.com", ip="9.9.9.9")
    with pytest.raises(TooManyRequestsError):
        _submit(db, "k5@example.com", ip="9.9.9.9")


def test_email_limit_eleventh_rejected(db, mailer):
    for i in range(10):
        _submit(db, "ayni@example.com", ip=f"10.0.0.{i}")
    with pytest.raises(TooManyRequestsError):
        _submit(db, "ayni@example.com", ip="10.0.0.99")


def test_unknown_requires_company(db, mailer):
    with pytest.raises(InvalidInputError):
        _submit(db, "yeni@example.com", company_name="  ")


def test_company_required_even_for_known(db, mailer, known):
    # Sadece tanınmayanda zorunlu olsaydı 422/200 farkı e-postanın müşteri olup olmadığını sızdırırdı.
    with pytest.raises(InvalidInputError):
        _submit(db, known.email, company_name="")


@pytest.mark.parametrize("kw", [
    {"subject": "x" * 201}, {"subject": " "}, {"category": "X"}, {"body": "x" * 5001}, {"body": ""},
    {"contact_name": "x" * 101}, {"company_name": "x" * 201},
])
def test_field_limits(db, mailer, kw):
    with pytest.raises(InvalidInputError):
        _submit(db, "yeni@example.com", **kw)


@pytest.mark.parametrize("email", ["", "adres-yok", "a@b", "a b@example.com", "x" * 190 + "@example.com",
                                   "a@example.com\r\nBcc: z@example.com"])
def test_bad_email_rejected(db, mailer, email):
    with pytest.raises(InvalidInputError):
        _submit(db, email)


def test_ip_not_stored_raw(db, mailer):
    _submit(db, "yeni@example.com", ip="1.2.3.4")
    sub = db.scalars(select(WidgetSubmission)).one()
    assert sub.ip_hash != "1.2.3.4" and len(sub.ip_hash) == 64 and sub.ip_hash == intake.ip_hash("1.2.3.4")


def test_agent_quota_full_still_same_outcome(db, mailer, known, monkeypatch):
    # Kota doluyken bilinen müşteride 429, tanınmayanda 200 olsaydı fark e-postanın müşteri olduğunu ele verirdi.
    from app.services import agent_runs

    def full(*a, **kw):
        raise TooManyRequestsError("Saatlik ajan görevi sınırı doldu.")
    monkeypatch.setattr(agent_runs, "create_run", full)
    _submit(db, known.email)  # hata fırlatmamalı
    t = db.scalars(select(Ticket).where(Ticket.channel == TicketChannel.WIDGET)).one()
    assert t.customer_id == known.id and len(mailer.sent) == 1
