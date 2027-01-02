"""Talep işlemleri. Panel ve ajan araçları (search_tickets, get_ticket, draft_reply,
update_ticket_status) aynı fonksiyonları çağırır; kural tek yerde kalır.
"""
import hashlib
from datetime import datetime

from sqlalchemy import String, cast, select
from sqlalchemy.orm import Session

from app.core.errors import AlreadyRepliedError, AppError, ConflictError, InvalidTransitionError, NotFoundError
from app.models.enums import (
    TICKET_TRANSITIONS,
    MessageKind,
    Priority,
    TicketCategory,
    TicketStatus,
    can_transition,
)
from app.models.tables import AuditEvent, Ticket, TicketMessage
from app.repositories import tickets as repo
from app.services import audit, webhooks

MAX_LIMIT = 200
LABELS = {"status": "durum", "priority": "öncelik", "category": "kategori"}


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
    # key_share (FOR NO KEY UPDATE): iki güncelleme birbirini bekler, ama bu talebe taslak yazan ve hâlâ
    # çalışan ajanın FK kilidini beklemez (yoksa müşteri talebini geri çekerken model cevabını beklerdi).
    ticket = s.get(Ticket, ticket_id, with_for_update={"key_share": True} if lock else None, populate_existing=lock)
    if ticket is None:
        raise NotFoundError(f"Talep {ticket_id} bulunamadı")
    return ticket


def lock_ticket(s: Session, ticket_id: int) -> Ticket:
    return _get_plain(s, ticket_id, lock=True)


def update_ticket(s: Session, ticket_id: int, *, status: TicketStatus | None = None,
                  priority: Priority | None = None, category: TicketCategory | None = None,
                  undo: bool = False, reason: str | None = None, seen: dict | None = None) -> Ticket:
    """Durum, öncelik ve/veya kategori günceller. Önce her şey kontrol edilir, sonra yazılır:
    geçersiz bir durum geçişi varsa diğerleri de değişmez (yarım güncelleme olmaz).
    reason: önceliği model koyduysa sebebi (services/severity.py), denetim kaydına yazılır.
    seen: panelin ekranda gösterdiği değerler; değiştirilecek alan bu arada başkasınca değiştiyse ret (409).
    undo: önceki değere dönüş; geçiş kuralı aranmaz (yanlışlıkla çözülen talep yeniden açılır).
    """
    # Kilit: aynı anda iki güncelleme (onaylanan öneri + panel) ikisi de eski durumu okuyup sonra yazan
    # kazanmasın; ikincisi bekler, güncel durumu görür (RESOLVED -> ... yine reddedilir). Denetim 16 Aralık.
    ticket = _get_plain(s, ticket_id, lock=True)
    # Kilit aynı ana rastlayanı sıraya koyar; eski sayfadan dakikalar sonra gelen değişikliği bu kontrol yakalar.
    wanted = {"status": status, "priority": priority, "category": category}
    stale = [LABELS[f] for f, v in (seen or {}).items()
             if wanted[f] is not None and getattr(ticket, f) not in (v, wanted[f])]
    if stale:
        raise ConflictError(f"Siz bakarken başkası değiştirdi: {', '.join(stale)}. Güncel değere bakıp yeniden deneyin.")
    before: dict = {}
    after: dict = {}
    # Aynı duruma "geçiş" bir şey değiştirmez; hata saymıyoruz (aynı isteği iki kez göndermek güvenli).
    if status is not None and status != ticket.status:
        if not undo and not can_transition(TICKET_TRANSITIONS, ticket.status, status):
            raise InvalidTransitionError(f"{ticket.status} -> {status} geçişi izinli değil")
        before["status"], after["status"] = str(ticket.status), str(status)
        ticket.status = status
    if priority is not None and priority != ticket.priority:
        before["priority"], after["priority"] = str(ticket.priority), str(priority)
        ticket.priority = priority
    if category is not None and category != ticket.category:
        before["category"], after["category"] = str(ticket.category), str(category)
        ticket.category = category
    s.flush()
    if after:
        if reason:
            after["reason"] = reason
        audit.record(s, audit.TICKET_UPDATED, "ticket", ticket_id, before, after)
    return ticket


# Panelden ve ajandan eklenebilen mesaj türleri. CUSTOMER müşteriden gelir, REPLY ise
# gerçek gönderim olduğu için (henüz gönderim yok) dışarıdan yazılamaz.
WRITABLE_KINDS = {MessageKind.INTERNAL_NOTE, MessageKind.DRAFT}


def add_message(s: Session, ticket_id: int, *, kind: MessageKind, author: str,
                body: str, review: dict | None = None) -> TicketMessage:
    if kind not in WRITABLE_KINDS:
        raise ValueError(f"{kind} türünde mesaj eklenemez")
    _get_plain(s, ticket_id)
    message = TicketMessage(ticket_id=ticket_id, kind=kind, author=author, body=body, review=review)
    s.add(message)
    s.flush()  # id ve created_at veritabanından gelsin
    # Taslağın sürüm 1'i bu kayıt (sonraki sürümler draft.edited).
    audit.record(s, audit.MESSAGE_ADDED, "message", message.id,
                 after={"ticket_id": ticket_id, "kind": str(kind), "author": author, "body": body})
    return message


# ---------- Taslak geçmişi (Aşama 1c) ----------
# Sürümler ayrı tabloda değil denetim kaydında: sürüm 1 = message.added, sonrakiler draft.edited.
# Onay = "gönderime hazır cevap" (REPLY); gerçek gönderim kanalı sonraki aşama (spec §6.11).


DRAFT_MAX = 4000  # API şemasıyla aynı (DraftEdit); panel formu şemadan geçmediği için burada da


def _check_len(body: str) -> None:
    if len(body) > DRAFT_MAX:
        raise AppError(f"Taslak en fazla {DRAFT_MAX} karakter olabilir")


def _draft_for_update(s: Session, ticket_id: int, message_id: int) -> TicketMessage:
    # Kilit: iki onay ya da onay + düzenleme aynı anda gelirse ikincisi güncel türü görür.
    m = s.scalar(select(TicketMessage).where(TicketMessage.id == message_id, TicketMessage.ticket_id == ticket_id)
                 .with_for_update())
    if m is None:
        raise NotFoundError(f"Talep {ticket_id} için taslak {message_id} bulunamadı")
    if m.kind != MessageKind.DRAFT:
        raise InvalidTransitionError("Taslak zaten onaylandı" if m.kind == MessageKind.REPLY
                                     else "Bu mesaj taslak değil")
    return m


def edit_draft(s: Session, ticket_id: int, message_id: int, body: str, shown_sha: str | None = None) -> TicketMessage:
    body = body.strip()
    if not body:
        raise ValueError("Taslak boş olamaz")
    _check_len(body)
    m = _draft_for_update(s, ticket_id, message_id)
    if shown_sha is not None and body_sha(m.body) != shown_sha:
        raise InvalidTransitionError("Taslak siz düzenlerken değişti; yazdığınızı kopyalayıp sayfayı yenileyin")
    if body != m.body:
        _replace_body(s, m, body)
        s.flush()
    return m


def _replace_body(s: Session, m: TicketMessage, body: str) -> None:
    """İnsan düzenlemesi: sürüm denetim kaydına; denetleyici kararı eski metne aitti, kayda taşınır ve silinir."""
    before = {"body": m.body} | ({"review": m.review} if m.review else {})
    audit.record(s, audit.DRAFT_EDITED, "message", m.id, before, {"body": body})
    m.body, m.review = body, None


def body_sha(body: str) -> str:
    """Onaylayana gösterilen sürümün parmak izi (formda gizli alan)."""
    return hashlib.sha256(body.encode()).hexdigest()


def _replied_since(s: Session, m: TicketMessage) -> bool:
    """Taslak yazıldıktan sonra bu talebe başka cevap onaylandı mı: öyleyse taslak o cevabı bilmeden yazılmış."""
    replies = select(cast(TicketMessage.id, String)).where(TicketMessage.ticket_id == m.ticket_id,
                                                           TicketMessage.kind == MessageKind.REPLY)
    return s.scalar(select(AuditEvent.id).where(
        AuditEvent.target_type == "message", AuditEvent.target_id.in_(replies), AuditEvent.action == audit.DRAFT_APPROVED,
        AuditEvent.at > m.created_at).limit(1)) is not None


def approve_draft(s: Session, ticket_id: int, message_id: int, approver: str,
                  body: str | None = None, shown_sha: str | None = None, second: bool = False) -> TicketMessage:
    """Onaylayan neyi gördüyse onu onaylar: gösterilen sürüm (shown_sha) bu arada değiştiyse ret;
    formdaki metin farklıysa önce onaylayanın düzenlemesi olarak kaydedilir, sonra onaylanır.
    second: onaylayan, müşteriye ikinci cevap gideceğini bilerek onaylıyor."""
    if body is not None:
        _check_len(body.strip())
    m = _draft_for_update(s, ticket_id, message_id)
    if lock_ticket(s, ticket_id).status == TicketStatus.WITHDRAWN:
        raise InvalidTransitionError("Müşteri talebi geri çekti; cevap gönderilmez")
    if shown_sha is not None and body_sha(m.body) != shown_sha:
        raise InvalidTransitionError("Taslak siz incelerken değişti; sayfayı yenileyip yeni sürümü inceleyin")
    # Talep kilidi yukarıda alındı: aynı anda onaylanan iki taslaktan ikincisi birincinin kaydını görür.
    if not second and _replied_since(s, m):
        raise AlreadyRepliedError("Bu taslak yazıldıktan sonra talebe başka bir cevap onaylandı. Onaylarsanız müşteriye ikinci cevap gider.")
    if body is not None and body.strip() and body.strip() != m.body:
        _replace_body(s, m, body.strip())
    audit.record(s, audit.DRAFT_APPROVED, "message", m.id, {"kind": "DRAFT", "author": m.author},
                 {"kind": "REPLY", "author": approver[:100], "body": m.body})
    m.kind, m.author = MessageKind.REPLY, approver[:100]
    s.flush()
    # Cevabı müşteriye kiracının kendi sistemi gönderir: olay onayla aynı transaction'da kuyruğa.
    webhooks.emit(s, "reply.approved", {"ticket_id": ticket_id, "message_id": m.id, "body": m.body,
                                        "approved_by": approver[:100], "customer_email": m.ticket.customer.email})
    return m


def _remove(s: Session, m: TicketMessage, action: str, note: str) -> None:
    """Mesaj talepten kalkar, metni denetim kaydında kalır."""
    audit.record(s, action, "message", m.id,
                 {"ticket_id": m.ticket_id, "kind": str(m.kind), "author": m.author, "body": m.body},
                 {"note": note} if note else None)
    s.delete(m)
    s.flush()


def discard_draft(s: Session, ticket_id: int, message_id: int, note: str = "") -> None:
    """Onaylanmamış taslağı atar; onaylanmış cevap müşteriye gitmiş sayılır, atılamaz."""
    _remove(s, _draft_for_update(s, ticket_id, message_id), audit.DRAFT_DISCARDED, note)


def remove_note(s: Session, message_id: int, note: str = "") -> bool:
    """Geri alınan iç not (actions.undo). False: not artık yok."""
    m = s.get(TicketMessage, message_id, with_for_update=True)
    if m is None or m.kind != MessageKind.INTERNAL_NOTE:
        return False
    _remove(s, m, audit.MESSAGE_REMOVED, note)
    return True


def draft_versions(s: Session, message_id: int) -> list:
    return [e for e in audit.history(s, "message", message_id)
            if e.action in (audit.MESSAGE_ADDED, audit.DRAFT_EDITED)]


def message_history(s: Session, ticket: Ticket) -> dict[int, list]:
    """Talep sayfası için: taslak/cevap mesajı -> denetim kayıtları (tek sorgu)."""
    ids = [str(m.id) for m in ticket.messages if m.kind in (MessageKind.DRAFT, MessageKind.REPLY)]
    if not ids:
        return {}
    rows = s.scalars(select(AuditEvent).where(AuditEvent.target_type == "message", AuditEvent.target_id.in_(ids))
                     .order_by(AuditEvent.at, AuditEvent.id))
    out: dict[int, list] = {}
    for e in rows:
        out.setdefault(int(e.target_id), []).append(e)
    return out
