"""Talep işlemleri. Panel ve ajan araçları (search_tickets, get_ticket, draft_reply,
update_ticket_status) aynı fonksiyonları çağırır; kural tek yerde kalır.
"""
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.errors import InvalidTransitionError, NotFoundError
from app.models.enums import (
    TICKET_TRANSITIONS,
    MessageKind,
    Priority,
    TicketCategory,
    TicketStatus,
    can_transition,
)
from app.models.tables import Ticket, TicketMessage
from app.repositories import tickets as repo

MAX_LIMIT = 200


def search_tickets(
    s: Session,
    *,
    status: TicketStatus | None = None,
    category: TicketCategory | None = None,
    priority: Priority | None = None,
    q: str | None = None,
    created_from: datetime | None = None,
    customer_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Ticket]:
    # API zaten 1..200 sınırlıyor; ajan aracı doğrudan çağırdığında da sınır geçerli olsun.
    limit = max(1, min(limit, MAX_LIMIT))
    if q:
        q = q.replace("\x00", "") or None  # Postgres metninde NUL olamaz (DataError)
    return repo.search(s, status=status, category=category, priority=priority, q=q,
                       created_from=created_from, customer_id=customer_id,
                       limit=limit, offset=max(0, offset))


def get_ticket(s: Session, ticket_id: int) -> Ticket:
    ticket = repo.get_with_messages(s, ticket_id)
    if ticket is None:
        raise NotFoundError(f"Talep {ticket_id} bulunamadı")
    return ticket


def _get_plain(s: Session, ticket_id: int, lock: bool = False) -> Ticket:
    ticket = s.get(Ticket, ticket_id, with_for_update=lock)
    if ticket is None:
        raise NotFoundError(f"Talep {ticket_id} bulunamadı")
    return ticket


def update_ticket(s: Session, ticket_id: int, *, status: TicketStatus | None = None,
                  priority: Priority | None = None) -> Ticket:
    """Durum ve/veya öncelik günceller. Önce her şey kontrol edilir, sonra yazılır:
    geçersiz bir durum geçişi varsa öncelik de değişmez (yarım güncelleme olmaz).
    """
    # Kilit: aynı anda iki güncelleme (onaylanan öneri + panel) ikisi de eski durumu okuyup sonra yazan
    # kazanmasın; ikincisi bekler, güncel durumu görür (RESOLVED -> ... yine reddedilir). Denetim 16 Aralık.
    ticket = _get_plain(s, ticket_id, lock=True)
    # Aynı duruma "geçiş" bir şey değiştirmez; hata saymıyoruz (aynı isteği iki kez göndermek güvenli).
    if status is not None and status != ticket.status:
        if not can_transition(TICKET_TRANSITIONS, ticket.status, status):
            raise InvalidTransitionError(f"{ticket.status} -> {status} geçişi izinli değil")
        ticket.status = status
    if priority is not None:
        ticket.priority = priority
    s.flush()
    return ticket


# Panelden ve ajandan eklenebilen mesaj türleri. CUSTOMER müşteriden gelir, REPLY ise
# gerçek gönderim olduğu için (henüz gönderim yok) dışarıdan yazılamaz.
WRITABLE_KINDS = {MessageKind.INTERNAL_NOTE, MessageKind.DRAFT}


def add_message(s: Session, ticket_id: int, *, kind: MessageKind, author: str,
                body: str) -> TicketMessage:
    if kind not in WRITABLE_KINDS:
        raise ValueError(f"{kind} türünde mesaj eklenemez")
    _get_plain(s, ticket_id)
    message = TicketMessage(ticket_id=ticket_id, kind=kind, author=author, body=body)
    s.add(message)
    s.flush()  # id ve created_at veritabanından gelsin
    return message
