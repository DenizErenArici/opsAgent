from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.enums import Priority, TicketCategory, TicketStatus
from app.models.tables import Ticket


def _like_pattern(q: str) -> str:
    # LIKE'ta % ve _ joker karakterdir; kullanıcının yazdığı metin düz aranmalı.
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def search(
    s: Session,
    *,
    status: TicketStatus | None,
    category: TicketCategory | None,
    priority: Priority | None,
    q: str | None,
    created_from: datetime | None,
    customer_id: int | None,
    limit: int,
    offset: int,
) -> list[Ticket]:
    stmt = select(Ticket).options(joinedload(Ticket.customer))  # liste firma adını gösterir
    # Geri çekilen talep sadece o durum istenirse listelenir.
    stmt = stmt.where(Ticket.status == status if status is not None else Ticket.status != TicketStatus.WITHDRAWN)
    if category is not None:
        stmt = stmt.where(Ticket.category == category)
    if priority is not None:
        stmt = stmt.where(Ticket.priority == priority)
    if customer_id is not None:
        stmt = stmt.where(Ticket.customer_id == customer_id)
    if created_from is not None:
        stmt = stmt.where(Ticket.created_at >= created_from)
    if q:
        pattern = _like_pattern(q)
        stmt = stmt.where(or_(Ticket.subject.ilike(pattern, escape="\\"),
                              Ticket.body.ilike(pattern, escape="\\")))
    # id ikinci sıralama: aynı saniyede açılan talepler her seferinde aynı sırada gelsin.
    stmt = stmt.order_by(Ticket.created_at.desc(), Ticket.id.desc()).limit(limit).offset(offset)
    return list(s.scalars(stmt))


def get_with_messages(s: Session, ticket_id: int) -> Ticket | None:
    return s.scalar(
        select(Ticket)
        .options(joinedload(Ticket.customer), selectinload(Ticket.messages))
        .where(Ticket.id == ticket_id)
        # Oturumda önceden yüklenmiş mesaj listesi yeniden okunsun (aynı oturumda eklenen taslak görünsün).
        .execution_options(populate_existing=True)
    )
