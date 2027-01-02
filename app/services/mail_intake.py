"""Gelen mail -> talep (DECISIONS #78). Her mail bir talep açar; iletme o talebin üstünde bir işlemdir.

Şimdilik mail panelden denenir (POST /mail-rules/try). Gerçek gelen posta servisi bağlanınca receive()'i
imzası doğrulanmış bir webhook çağıracak; gönderenin gerçekliği (SPF/DKIM sonucu) o zaman kontrol edilecek.
"""
import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.errors import InvalidInputError, TooManyRequestsError
from app.models.enums import MessageKind, Priority, RunStatus, TicketCategory, TicketChannel
from app.models.tables import AgentRun, Customer, PendingAction, Ticket, TicketMessage
from app.services import agent_runs, audit, jobs, mail_rules
from app.services import tickets as tickets_service
from app.services.intake import add_customer_message

log = logging.getLogger(__name__)

FORWARD_TASK = ("Talep #{id} e-postayla geldi. Konusuna uyan iletme kuralını seçip iletmeyi öner. "
                "Hiçbir kural uymuyorsa iletme; nedenini tek cümleyle yaz.")
DRAFT_TASK = "Talep #{id} için müşteriye cevap taslağı hazırla."


@dataclass
class MailIn:
    sender: str
    sender_name: str
    subject: str
    body: str
    message_id: str = ""
    automated: bool = False  # Auto-Submitted başlığı "no" değil: otomatik yanıt, tatil mesajı, kendi ilettiğimiz


def receive(s: Session, m: MailIn) -> tuple[Ticket, AgentRun | None]:
    """Talebi açar, ajanı başlatır. Aynı Message-ID ikinci kez gelirse eski talep döner, hiçbir şey başlamaz."""
    mail_rules.check_allowed(s)
    email = mail_rules.clean_address(m.sender)
    body = m.body.replace("\x00", "")
    if not body.strip():
        raise InvalidInputError("Mail metni boş.")
    subject = " ".join(m.subject.replace("\x00", "").split())[:200] or "(konu yok)"
    name = " ".join(m.sender_name.replace("\x00", "").split())[:100] or email[:100]
    message_id = m.message_id.strip()[:300] or None
    if message_id and (old := s.scalar(select(Ticket).where(Ticket.mail_message_id == message_id))):
        return old, None
    customer = s.scalar(select(Customer).where(Customer.email == email))
    if customer is None:
        customer = Customer(company_name=name, contact_name=name, email=email)
        s.add(customer)
        s.flush()
    # Aynı mail aynı anda iki kez gelirse ikincisini unique index reddeder; servis yeniden dener ve eskisini bulur.
    ticket = Ticket(customer_id=customer.id, subject=subject, body=body, category=TicketCategory.OTHER,
                    priority=Priority.MEDIUM, channel=TicketChannel.MAIL, mail_message_id=message_id)
    s.add(ticket)
    s.flush()
    audit.record(s, audit.MAIL_RECEIVED, "ticket", ticket.id, after={"subject": subject, "automated": m.automated})
    add_customer_message(s, ticket.id, name, body)
    if m.automated:  # döngü koruması: iki otomatik sistem birbirine yazıp durmasın
        tickets_service.add_message(s, ticket.id, kind=MessageKind.INTERNAL_NOTE, author="OpsAgent",
                                    body="Otomatik gönderilmiş mail (ör. tatil yanıtı). Ajan başlatılmadı, iletilmedi.")
        return ticket, None
    jobs.enqueue(s, "severity", {"ticket_id": ticket.id})
    task = FORWARD_TASK if mail_rules.list_rules(s, active_only=True) else DRAFT_TASK
    try:
        return ticket, agent_runs.create_run(s, task.format(id=ticket.id), agent_runs.MAIL, None,
                                             target_ticket_id=ticket.id)
    except TooManyRequestsError:  # talep kaybolmasın, ekip elle bakar
        log.warning("ajan kotası dolu: mail talebi #%s ajansız açıldı", ticket.id)
        return ticket, None


# shortcut: son 100 mail, süzme panelde; günde yüzlerce mail alan şirkette imleçli sayfalama gerekir.
INBOX_LIMIT = 100


def inbox(s: Session) -> list[dict]:
    """Gelen mailler ve her birinin durumu. Durum saklanmaz, kayıtlardan okunur: iletme işlemi varsa onun
    durumu, yoksa görevinki; görev bittiyse taslak yazılmış (DRAFTED) ya da hiçbir kural uymamıştır (NO_RULE)."""
    rows = list(s.scalars(select(Ticket).options(joinedload(Ticket.customer)).where(Ticket.channel == TicketChannel.MAIL)
                          .order_by(Ticket.created_at.desc(), Ticket.id.desc()).limit(INBOX_LIMIT)))
    ids = [t.id for t in rows]
    runs = {r.target_ticket_id: r for r in s.scalars(
        select(AgentRun).where(AgentRun.target_ticket_id.in_(ids)).order_by(AgentRun.created_at))}
    forwards = {tid: a for a, tid in s.execute(
        select(PendingAction, AgentRun.target_ticket_id).join(AgentRun, AgentRun.id == PendingAction.run_id)
        .where(AgentRun.target_ticket_id.in_(ids), PendingAction.tool_name == "forward_mail")
        .order_by(PendingAction.created_at))}
    drafted = set(s.scalars(select(TicketMessage.ticket_id).where(
        TicketMessage.ticket_id.in_(ids), TicketMessage.kind.in_([MessageKind.DRAFT, MessageKind.REPLY]))))

    def state(t: Ticket) -> str:
        if t.id in forwards:
            return forwards[t.id].status
        run = runs.get(t.id)
        if run is None:
            return "NO_RUN"
        if run.status != RunStatus.DONE:
            return run.status
        return "DRAFTED" if t.id in drafted else "NO_RULE"

    def run_id(t: Ticket):
        if t.id in forwards:
            return forwards[t.id].run_id
        return runs[t.id].id if t.id in runs else None

    return [{"ticket_id": t.id, "sender": t.customer.email, "sender_name": t.customer.contact_name, "subject": t.subject,
             "body": t.body, "created_at": t.created_at, "state": state(t), "run_id": run_id(t)} for t in rows]
