"""Görev kutusundaki silik öneri: şirketin açık işlerinden en çok üç hazır görev (DECISIONS #72).

Model çağrılmaz, seçim SQL kuralıyla: hızlı, kotasız, aynı durumda aynı sonuç. Dönen sadece tür + talep
numarası + öncelik; cümleyi panel kurar. Talep metni öneriye girmez: müşteri, çalışanın kutusuna yazı yazdıramaz.
"""
from sqlalchemy import and_, case, exists, or_, select
from sqlalchemy.orm import Session

from app.models.enums import ActionStatus, MessageKind, Priority, RunStatus, TicketCategory, TicketStatus
from app.models.tables import AgentRun, PendingAction, Ticket, TicketMessage

_URGENCY = case((Ticket.priority == Priority.HIGH, 0), (Ticket.priority == Priority.MEDIUM, 1), else_=2)
_LAST_KIND = (select(TicketMessage.kind).where(TicketMessage.ticket_id == Ticket.id)
              .order_by(TicketMessage.created_at.desc(), TicketMessage.id.desc()).limit(1)
              .correlate(Ticket).scalar_subquery())
_REPLIED = exists().where(TicketMessage.ticket_id == Ticket.id, TicketMessage.kind == MessageKind.REPLY)
_ANSWERED = exists().where(TicketMessage.ticket_id == Ticket.id,
                           TicketMessage.kind.in_((MessageKind.DRAFT, MessageKind.REPLY)))

# Sıra önem sırası: cevabımıza müşteri yanıt verdi > cevaplanmamış talep > sınıflandırılmamış talep.
RULES = [
    ("status", (Ticket.status == TicketStatus.WAITING, _REPLIED, _LAST_KIND == MessageKind.CUSTOMER)),
    ("draft", (or_(Ticket.status == TicketStatus.OPEN,
                   and_(Ticket.status == TicketStatus.WAITING, _LAST_KIND == MessageKind.CUSTOMER)), ~_ANSWERED)),
    # Ajan bu talebe bir kez bakmışsa tekrar önerilmez: kategori gerçekten OTHER olabilir.
    ("category", (Ticket.status == TicketStatus.OPEN, Ticket.category == TicketCategory.OTHER,
                  ~exists().where(AgentRun.target_ticket_id == Ticket.id))),
]


def suggestions(s: Session) -> list[dict]:
    """Kural başına en acil, sonra en eski talep. Ajanın üzerinde çalıştığı ya da onay bekleyen talep atlanır."""
    busy = set(s.scalars(select(AgentRun.target_ticket_id).where(
        AgentRun.target_ticket_id.is_not(None), AgentRun.status.in_((RunStatus.RUNNING, RunStatus.WAITING_APPROVAL)))))
    # Dış aracın argümanı da "ticket_id" adını taşıyabilir: metin ya da sütuna sığmayan sayı bizim numaramız değil.
    busy |= {n for a in s.scalars(select(PendingAction.args).where(PendingAction.status == ActionStatus.PENDING))
             if type(n := a.get("ticket_id")) is int and 0 < n < 2**31}
    out = []
    for kind, where in RULES:
        row = s.execute(select(Ticket.id, Ticket.priority).where(*where, Ticket.id.not_in(busy))
                        .order_by(_URGENCY, Ticket.created_at, Ticket.id).limit(1)).first()
        if row:
            busy.add(row.id)
            out.append({"kind": kind, "ticket_id": row.id, "priority": row.priority})
    return out
