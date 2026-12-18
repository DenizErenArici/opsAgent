"""Aynı talebin durumu aynı anda iki yerden değişirse (onaylanan öneri + panel) kural bozulmamalı."""
import threading

import pytest
from sqlalchemy import select, update

from app.core.db import tenant_session
from app.core.errors import InvalidTransitionError
from app.models.enums import TicketStatus
from app.models.tables import Ticket
from app.services import tickets


def test_resolved_ticket_cannot_be_reopened_by_concurrent_update(postgres):
    # Gerçek iki bağlantı (geliştirme DB'sindeki seed verisi). Denetim (16 Aralık): kilit yokken
    # ikisi de OPEN okuyordu, sonra yazan kazanıyordu: çözülmüş talep "İşlemde"ye dönüyordu.
    with tenant_session(1) as setup:
        ticket_id = setup.scalar(select(Ticket.id).where(Ticket.status == TicketStatus.OPEN)
                                 .order_by(Ticket.id).limit(1))
    if ticket_id is None:
        pytest.skip("geliştirme DB'sinde açık talep yok: python -m seed")
    outcome = {}
    try:
        with tenant_session(1) as w1:
            tickets.update_ticket(w1, ticket_id, status=TicketStatus.RESOLVED)  # kilit w1'de

            def second():
                with tenant_session(1) as w2:
                    try:
                        tickets.update_ticket(w2, ticket_id, status=TicketStatus.IN_PROGRESS)
                        w2.commit()
                        outcome["result"] = "yazdı"
                    except InvalidTransitionError:
                        w2.rollback()
                        outcome["result"] = "reddedildi"

            t = threading.Thread(target=second)
            t.start()
            t.join(timeout=1)  # w2, w1'in kilidinde beklemeli (ya da kilitsiz okuyup ilerlemeli)
            w1.commit()
            t.join(timeout=10)
        with tenant_session(1) as check:
            final = check.scalar(select(Ticket.status).where(Ticket.id == ticket_id))
        assert outcome["result"] == "reddedildi" and final == TicketStatus.RESOLVED
    finally:
        with tenant_session(1) as cleanup:
            cleanup.execute(update(Ticket).where(Ticket.id == ticket_id)
                            .values(status=TicketStatus.OPEN))
            cleanup.commit()
