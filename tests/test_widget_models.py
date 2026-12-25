"""Aşama 5b Task 1: widget tabloları, talep kanalı, aboneliksiz müşteri."""
from sqlalchemy import select

from app.agent.tools import read
from app.core.tenancy import set_tenant
from app.models.enums import SubmissionStatus, TicketCategory, TicketChannel
from app.models.tables import Customer, Ticket, WidgetSubmission
from app.services import customers


def _planless(db) -> Customer:
    c = Customer(company_name="Yeni Ltd", contact_name="Ayşe Yılmaz", email="yeni@example.com")
    db.add(c)
    db.flush()
    return c


def test_customer_without_plan_reads_none(db):
    c = _planless(db)
    got, plan = customers.get_customer_and_plan(db, c.id)
    assert got.id == c.id and plan is None
    assert read.get_customer_plan(db, read.CustomerIdArgs(customer_id=c.id))["plan"] is None


def test_change_plan_opens_first_subscription(db):
    c = _planless(db)
    customers.change_plan(db, c.id, "PRO", changed_by="test", reason="ilk plan")
    _, plan = customers.get_customer_and_plan(db, c.id)
    assert plan.code == "PRO"


def test_ticket_channel_default_seed(db):
    c = _planless(db)
    t = Ticket(customer_id=c.id, subject="s", body="b", category=TicketCategory.OTHER, priority="LOW")
    db.add(t)
    db.flush()
    db.refresh(t)
    assert t.channel == TicketChannel.SEED and t.access_hash is None


def test_widget_submission_rls(tenant2, db):  # tenant2 önce: db fixture tabloları kilitler
    set_tenant(db, tenant2)
    db.add(WidgetSubmission(email="x@example.com", contact_name="X", company_name="", subject="s", body="b",
                            category=TicketCategory.OTHER, status=SubmissionStatus.UNVERIFIED, ip_hash="0" * 64))
    db.flush()
    set_tenant(db, 1)
    assert db.scalars(select(WidgetSubmission)).all() == []
