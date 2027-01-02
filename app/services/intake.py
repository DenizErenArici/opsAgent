"""Widget formundan gelen talebin kabulü (Aşama 5b, spec §6.1).

Akış: bot işaretleri (bal küpü, imzalı süre) → alan doğrulama → hız sınırı → gönderim kaydı →
bilinen müşteri hemen kabul (talep + ajan), tanınmayan e-posta doğrulama bağlantısı alır.
Çağıran her durumda aynı cevabı verir: form, bir e-postanın müşteri olup olmadığını sızdırmaz.

Kiracı bağlamı çağıranda kurulur (set_tenant). Anahtarların ve IP'nin sadece özeti saklanır.
"""
import hashlib
import hmac
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import config, ratelimit
from app.core.errors import InvalidInputError, InvalidTransitionError, NotFoundError, TooManyRequestsError
from app.core.ratelimit import PostgresRateLimiter
from app.core.tenancy import current_tenant
from app.models.enums import MessageKind, Priority, SubmissionStatus, TicketCategory, TicketChannel, TicketStatus
from app.models.tables import Customer, Ticket, TicketMessage, WidgetSubmission
from app.services import agent_runs, audit, dedupe, jobs, outbox
from app.services import tickets as tickets_service
from app.services.auth import sha256_hex

log = logging.getLogger(__name__)

RECEIVED = "Talebiniz alındı; e-postanıza bağlantı gönderdik."
MIN_FILL_SECONDS = 3
TOKEN_TTL = timedelta(hours=24)
BODY_MAX = 5000
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
ACTOR = agent_runs.WIDGET


@dataclass
class SubmissionIn:
    email: str
    contact_name: str
    company_name: str
    subject: str
    body: str
    category: str
    honeypot: str = ""
    stamp: str = ""


def _hmac(message: str) -> str:
    if not config.SECRET_KEY:
        raise RuntimeError("SECRET_KEY yok: widget imzası ve IP özeti üretilemez.")
    return hmac.new(config.SECRET_KEY.encode(), message.encode(), hashlib.sha256).hexdigest()


def form_stamp(now: datetime) -> str:
    """Form sayfası açıldığı anı imzalı taşır; gönderimde 'ne kadar sürede dolduruldu' ölçülür."""
    ts = int(now.timestamp())
    return f"{ts}.{_hmac(f'stamp:{ts}')}"


def stamp_age(stamp: str, now: datetime) -> float | None:
    """Saniye cinsinden yaş; imza bozuksa None."""
    try:
        ts_text, sig = stamp.split(".", 1)
        ts = int(ts_text)
    except ValueError:
        return None
    if not hmac.compare_digest(sig, _hmac(f"stamp:{ts}")):
        return None
    return now.timestamp() - ts


def ip_hash(ip: str) -> str:
    return _hmac(f"ip:{ip}")


def new_token() -> tuple[str, str]:
    """(ham anahtar e-postaya, SHA-256 özeti DB'ye)."""
    raw = secrets.token_urlsafe(32)
    return raw, sha256_hex(raw)


def _field(value: str, name: str, max_len: int, *, required: bool = True) -> str:
    value = (value or "").strip()
    if required and not value:
        raise InvalidInputError(f"{name} boş olamaz.")
    if len(value) > max_len:
        raise InvalidInputError(f"{name} en fazla {max_len} karakter olabilir.")
    return value


def _validate(d: SubmissionIn) -> SubmissionIn:
    email = (d.email or "").strip().lower()
    if len(email) > 200 or not EMAIL_RE.match(email):
        raise InvalidInputError("E-posta adresi geçersiz.")
    if d.category not in TicketCategory.__members__:
        raise InvalidInputError("Kategori geçersiz.")
    # Şirket her gönderimde zorunlu: sadece tanınmayanda isteseydik cevap farkı müşteriyi ele verirdi.
    return SubmissionIn(email=email, contact_name=_field(d.contact_name, "Ad", 100),
                        company_name=_field(d.company_name, "Şirket", 200),
                        subject=_field(d.subject, "Konu", 200), body=_field(d.body, "Mesaj", BODY_MAX),
                        category=d.category)


def _is_bot(d: SubmissionIn, now: datetime) -> bool:
    age = stamp_age(d.stamp or "", now)
    return bool((d.honeypot or "").strip()) or age is None or age < MIN_FILL_SECONDS


def submit(s: Session, data: SubmissionIn, *, ip: str, tenant_slug: str, now: datetime,
           later: BackgroundTasks | None = None) -> None:
    """Hiçbir şey döndürmez: çağıran her durumda RECEIVED gösterir. Bot işaretinde sessizce çıkar.
    later: e-posta kayıttan sonra gider; SMTP hatası müşterinin talebini geri almasın."""
    if _is_bot(data, now):
        return
    d = _validate(data)
    tenant, ihash = current_tenant(s), ip_hash(ip)
    limiter = PostgresRateLimiter(s)
    if not limiter.hit(f"form-ip:{tenant}:{ihash}", *ratelimit.FORM_PER_IP) \
            or not limiter.hit(f"form-email:{tenant}:{sha256_hex(d.email)}", *ratelimit.FORM_PER_EMAIL):
        raise TooManyRequestsError("Çok fazla gönderim. Daha sonra tekrar deneyin.")
    audit.set_actor(s, ACTOR)
    sub = WidgetSubmission(email=d.email, contact_name=d.contact_name, company_name=d.company_name,
                           subject=d.subject, body=d.body, category=TicketCategory(d.category),
                           status=SubmissionStatus.UNVERIFIED, ip_hash=ihash)
    s.add(sub)
    s.flush()
    customer = _customer(s, d.email)
    audit.record(s, audit.WIDGET_SUBMITTED, "widget_submission", sub.id,
                 after={"subject": d.subject, "known": customer is not None})
    if customer is not None:
        accept(s, sub, tenant_slug=tenant_slug, customer=customer, later=later)
        return
    raw, sub.token_hash = new_token()
    outbox.send_mail(s, d.email, "Talebinizi doğrulayın",
                      "Destek talebinizi başlatmak için 24 saat içinde bu bağlantıyı açın:\n"
                      f"{config.BASE_URL}/w/{tenant_slug}/verify/{raw}\n\n"
                      "Bu talebi siz göndermediyseniz e-postayı yok sayın.", later=later)


def _customer(s: Session, email: str) -> Customer | None:
    # shortcut: e-posta tam eşleşme (CSV ve seed küçük harf yazar); karışık harfli eski kayıt eşleşmez.
    return s.scalar(select(Customer).where(Customer.email == email))


def accept(s: Session, sub: WidgetSubmission, *, tenant_slug: str,
           customer: Customer | None = None, later: BackgroundTasks | None = None) -> tuple[Ticket, str]:
    """Talebi açar, ajanı kuyruğa verir, takip bağlantısını e-postalar. Hepsi çağıranın transaction'ında.
    Tanınmayan kişi (doğrulamadan sonra) aboneliksiz müşteri olarak açılır. Dönen: (talep, ham takip anahtarı)."""
    customer = customer or _customer(s, sub.email)
    if customer is None:
        customer = Customer(company_name=sub.company_name, contact_name=sub.contact_name, email=sub.email)
        s.add(customer)
        s.flush()
    else:
        dup = dedupe.find_duplicate(s, customer.id, dedupe.ticket_text(sub.subject, sub.body))
        if dup is not None:
            return _merge(s, sub, dup, tenant_slug=tenant_slug, later=later)
    raw, access_hash = new_token()
    ticket = Ticket(customer_id=customer.id, subject=sub.subject, body=sub.body, category=sub.category,
                    priority=Priority.MEDIUM, channel=TicketChannel.WIDGET, access_hash=access_hash)
    s.add(ticket)
    s.flush()
    # Seed kuralı: ilk metin hem body hem CUSTOMER mesajı (panel yazışmayı mesajlardan gösterir).
    add_customer_message(s, ticket.id, sub.contact_name, sub.body)
    jobs.enqueue(s, "severity", {"ticket_id": ticket.id})
    try:
        agent_runs.create_run(s, f"Talep #{ticket.id} için müşteriye cevap taslağı hazırla.", ACTOR, None,
                             target_ticket_id=ticket.id)
    except TooManyRequestsError:
        # Kota doluyken 429 dönseydik bilinen/tanınmayan e-posta farkı sızardı: talep açık kalır, ekip yanıtlar.
        log.warning("ajan kotası dolu: widget talebi #%s ajansız açıldı", ticket.id)
    sub.status, sub.ticket_id = SubmissionStatus.ACCEPTED, ticket.id
    s.flush()
    outbox.send_mail(s, sub.email, f"Talebiniz alındı (#{ticket.id})",
                      f"Talebinizi ve cevaplarımızı bu bağlantıdan takip edebilirsiniz:\n"
                      f"{track_url(tenant_slug, raw)}\n\nBağlantıyı kimseyle paylaşmayın.", later=later)
    return ticket, raw


def _merge(s: Session, sub: WidgetSubmission, ticket: Ticket, *, tenant_slug: str,
           later: BackgroundTasks | None) -> tuple[Ticket, str]:
    """Benzer açık talep var: metin ona müşteri mesajı olarak eklenir, ajan yeniden çalışmaz.
    Takip anahtarı yenilenir (eski bağlantı geçersiz). Form cevabı yine aynı: birleştirme formda görünmez."""
    add_customer_message(s, ticket.id, sub.contact_name, sub.body)
    # shortcut: talep başına tek takip anahtarı; birleştirmede eski e-postadaki bağlantı çalışmaz.
    raw, ticket.access_hash = new_token()
    sub.status, sub.ticket_id = SubmissionStatus.MERGED, ticket.id
    s.flush()
    outbox.send_mail(s, sub.email, f"Mevcut talebiniz güncellendi (#{ticket.id})",
                      "Yeni mesajınız açık talebinize eklendi. Takip bağlantınız:\n"
                      f"{track_url(tenant_slug, raw)}\n\nBağlantıyı kimseyle paylaşmayın.", later=later)
    return ticket, raw


def track_url(tenant_slug: str, raw: str) -> str:
    return f"{config.BASE_URL}/t/{tenant_slug}/{raw}"


def add_customer_message(s: Session, ticket_id: int, author: str, body: str) -> TicketMessage:
    """Müşterinin sonraki mesajı (tekrar birleştirme, takip sayfasından yanıt). tickets.add_message CUSTOMER
    türünü kabul etmez (panel müşteri adına yazamaz); bu yol sadece müşterinin kendisinden gelir."""
    m = TicketMessage(ticket_id=ticket_id, kind=MessageKind.CUSTOMER, author=author[:100], body=body)
    s.add(m)
    s.flush()
    audit.record(s, audit.MESSAGE_ADDED, "message", m.id,
                 after={"ticket_id": ticket_id, "kind": str(MessageKind.CUSTOMER), "author": author[:100]})
    return m


def verify(s: Session, raw_token: str, *, tenant_slug: str, now: datetime,
           later: BackgroundTasks | None = None) -> str | None:
    """Tanınmayan e-postanın doğrulama bağlantısı. Geçerliyse talep açılır; dönen = takip anahtarı.
    Geçersiz, kullanılmış ya da süresi dolmuş anahtarda None (süresi dolanın durumu EXPIRED olur).
    Doğrulama anahtarı tek kullanımlık: kullanılınca silinir; takip anahtarı ayrıdır (accept üretir)."""
    sub = s.scalar(select(WidgetSubmission).where(
        WidgetSubmission.token_hash == sha256_hex(raw_token),
        WidgetSubmission.status == SubmissionStatus.UNVERIFIED).with_for_update())
    if sub is None:
        return None
    sub.token_hash = None
    if now - sub.created_at > TOKEN_TTL:
        sub.status = SubmissionStatus.EXPIRED
        s.flush()
        return None
    sub.verified_at = now
    audit.set_actor(s, ACTOR)
    _, track = accept(s, sub, tenant_slug=tenant_slug, later=later)
    return track


def ticket_for_token(s: Session, raw_token: str) -> Ticket | None:
    return s.scalar(select(Ticket).where(Ticket.access_hash == sha256_hex(raw_token)))


def reply(s: Session, raw_token: str, body: str, *, ip: str) -> Ticket:
    """Müşteri takip sayfasından yanıt ekler; ajan yeniden taslak hazırlar. Form ile aynı hız sınırları.
    Kapanmış talep yeniden açılmaz (geçiş tablosu: RESOLVED -> OPEN yasak): yeni talep açılmalı."""
    ticket = ticket_for_token(s, raw_token)
    if ticket is None:
        raise NotFoundError("Bağlantı geçersiz.")
    body = _field(body, "Mesaj", BODY_MAX)
    if ticket.status in (TicketStatus.RESOLVED, TicketStatus.WITHDRAWN):
        raise InvalidTransitionError("Bu talep kapandı; yeni bir talep açın.")
    tenant = current_tenant(s)
    limiter = PostgresRateLimiter(s)
    if not limiter.hit(f"form-ip:{tenant}:{ip_hash(ip)}", *ratelimit.FORM_PER_IP) \
            or not limiter.hit(f"form-email:{tenant}:{sha256_hex(ticket.customer.email)}", *ratelimit.FORM_PER_EMAIL):
        raise TooManyRequestsError("Çok fazla gönderim. Daha sonra tekrar deneyin.")
    audit.set_actor(s, ACTOR)
    add_customer_message(s, ticket.id, ticket.customer.contact_name, body)
    try:
        agent_runs.create_run(s, f"Talep #{ticket.id} için müşteriye cevap taslağı hazırla.", ACTOR, None,
                              target_ticket_id=ticket.id)
    except TooManyRequestsError:  # accept ile aynı: yanıt kaybolmasın, ekip ajansız yanıtlar
        log.warning("ajan kotası dolu: talep #%s yanıtı ajansız eklendi", ticket.id)
    return ticket


def withdraw(s: Session, raw_token: str) -> Ticket:
    """Müşteri talebini takip sayfasından geri çeker: talep kapanır, üzerinde çalışan ajan görevleri durur."""
    ticket = ticket_for_token(s, raw_token)
    if ticket is None:
        raise NotFoundError("Bağlantı geçersiz.")
    audit.set_actor(s, ACTOR)
    agent_runs.stop_for_ticket(s, ticket.id, "Müşteri talebini geri çekti")  # kilit sırası: önce run, sonra talep
    ticket = tickets_service.lock_ticket(s, ticket.id)
    if ticket.status == TicketStatus.WITHDRAWN:  # çift tıklama
        return ticket
    if ticket.status == TicketStatus.RESOLVED:
        raise InvalidTransitionError("Bu talep zaten kapandı.")
    before, ticket.status = str(ticket.status), TicketStatus.WITHDRAWN
    s.flush()
    audit.record(s, audit.TICKET_WITHDRAWN, "ticket", ticket.id, {"status": before}, {"status": "WITHDRAWN"})
    return ticket
