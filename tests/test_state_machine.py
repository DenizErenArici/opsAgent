"""Durum geçiş kuralları. Veritabanı gerekmez."""
from app.models.enums import (
    ACTION_TRANSITIONS,
    TICKET_TRANSITIONS,
    ActionStatus,
    TicketStatus,
    can_transition,
)


def test_resolved_ticket_cannot_reopen():
    assert not can_transition(TICKET_TRANSITIONS, TicketStatus.RESOLVED, TicketStatus.OPEN)


def test_open_ticket_can_be_resolved():
    assert can_transition(TICKET_TRANSITIONS, TicketStatus.OPEN, TicketStatus.RESOLVED)


def test_rejected_action_cannot_be_executed():
    assert not can_transition(ACTION_TRANSITIONS, ActionStatus.REJECTED, ActionStatus.EXECUTED)


def test_action_must_be_approved_before_execution():
    assert not can_transition(ACTION_TRANSITIONS, ActionStatus.PENDING, ActionStatus.EXECUTED)
    assert can_transition(ACTION_TRANSITIONS, ActionStatus.APPROVED, ActionStatus.EXECUTED)


def test_every_status_has_a_rule():
    # Yeni bir durum eklenip geçiş tablosu unutulursa bu test yakalar.
    assert set(TICKET_TRANSITIONS) == set(TicketStatus)
    assert set(ACTION_TRANSITIONS) == set(ActionStatus)
