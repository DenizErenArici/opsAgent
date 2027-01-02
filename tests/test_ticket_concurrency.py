"""Aynı talebin durumu aynı anda iki yerden değişirse (onaylanan öneri + panel) kural bozulmamalı."""
import threading

from sqlalchemy import delete, select, update

from app.core.db import tenant_session
from app.core.errors import AlreadyRepliedError, InvalidTransitionError
from app.models.enums import MessageKind, TicketStatus
from app.models.tables import Ticket, TicketMessage
from app.services import tickets


def test_resolved_ticket_cannot_be_reopened_by_concurrent_update(postgres):
    # Gerçek iki bağlantı (oturum başında commit'lenen seed verisi). Denetim (16 Aralık): kilit yokken
    # ikisi de OPEN okuyordu, sonra yazan kazanıyordu: çözülmüş talep "İşlemde"ye dönüyordu.
    with tenant_session(1) as setup:
        ticket_id = setup.scalar(select(Ticket.id).where(Ticket.status == TicketStatus.OPEN)
                                 .order_by(Ticket.id).limit(1))
    assert ticket_id is not None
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


def test_two_drafts_of_one_ticket_do_not_both_go_out_unnoticed(postgres):
    """İki çalışan aynı talebin iki ayrı taslağını aynı anda onaylar: ikincisi bekler, sonra uyarı alır."""
    with tenant_session(1) as setup:
        ticket_id = setup.scalar(select(Ticket.id).where(Ticket.status == TicketStatus.OPEN).order_by(Ticket.id).limit(1))
        drafts = [tickets.add_message(setup, ticket_id, kind=MessageKind.DRAFT, author="OpsAgent", body=f"Cevap {i}").id
                  for i in range(2)]
        setup.commit()
    outcome = {}
    try:
        with tenant_session(1) as w1:
            tickets.approve_draft(w1, ticket_id, drafts[0], "a@example.com")  # talep kilidi w1'de

            def second():
                with tenant_session(1) as w2:
                    try:
                        tickets.approve_draft(w2, ticket_id, drafts[1], "b@example.com")
                        outcome["result"] = "onaylandı"
                    except AlreadyRepliedError:
                        outcome["result"] = "uyarıldı"
                    w2.rollback()

            t = threading.Thread(target=second)
            t.start()
            t.join(timeout=1)
            assert outcome == {}  # w1 bitmeden karar veremez
            w1.commit()
            t.join(timeout=10)
        assert outcome["result"] == "uyarıldı"
        with tenant_session(1) as w3:  # bilerek ikinci cevap: olur
            assert tickets.approve_draft(w3, ticket_id, drafts[1], "b@example.com", second=True).kind == MessageKind.REPLY
            w3.rollback()
    finally:
        with tenant_session(1) as cleanup:
            cleanup.execute(delete(TicketMessage).where(TicketMessage.id.in_(drafts)))
            cleanup.commit()
