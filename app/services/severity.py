"""Yeni talebin önceliği (DECISIONS #83): worker işi `severity`, payload {"ticket_id": int}.

Model sadece ilk değeri koyar: öncelik bir kez elle (ya da onaylanan öneriyle) değiştiyse dokunmaz. Model kapalıysa
(SEVERITY_MODEL boş) ya da cevap vermediyse talep MEDIUM kalır. Sebep denetim kaydında: "neden yüksek" panelde görünür.
"""
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.agent.severity import get_severity
from app.models.enums import TicketStatus
from app.models.tables import AuditEvent, Ticket
from app.services import audit, tickets


def rate_ticket(s: Session, payload: dict) -> None:
    clf, ticket = get_severity(), s.get(Ticket, payload["ticket_id"])
    if clf is None or ticket is None:
        return
    rated = clf.rate(ticket.subject, ticket.body)
    # Model cevaplarken biri talebi değiştirmiş olabilir: karar kilit altında, güncel hale göre.
    ticket = tickets.lock_ticket(s, ticket.id)
    if rated is None or ticket.status in (TicketStatus.RESOLVED, TicketStatus.WITHDRAWN) or _decided(s, ticket.id):
        return
    tickets.update_ticket(s, ticket.id, priority=rated.priority, reason=rated.reason)


def _decided(s: Session, ticket_id: int) -> bool:
    return s.scalar(select(exists().where(
        AuditEvent.target_type == "ticket", AuditEvent.target_id == str(ticket_id),
        AuditEvent.action == audit.TICKET_UPDATED, AuditEvent.after.has_key("priority"))))


def reason_of(s: Session, ticket: Ticket) -> str | None:
    """Bugünkü önceliği model koyduysa sebebi (WORK_STOPPED ...); insan değiştirdiyse None."""
    last = s.scalar(select(AuditEvent).where(
        AuditEvent.target_type == "ticket", AuditEvent.target_id == str(ticket.id),
        AuditEvent.action == audit.TICKET_UPDATED, AuditEvent.after.has_key("priority"))
        .order_by(AuditEvent.at.desc(), AuditEvent.id.desc()).limit(1))
    return last and last.after.get("reason")
