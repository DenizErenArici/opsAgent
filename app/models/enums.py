"""Durum ve kategori değerleri + izin verilen durum geçişleri (state machine).

Veritabanı sadece değerin listede olup olmadığını kontrol eder (CHECK).
"Hangi durumdan hangisine geçilebilir" kuralı burada tanımlı; servis katmanı uygular.
"""
from enum import StrEnum


class TicketStatus(StrEnum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    WAITING = "WAITING"  # müşteriden cevap bekleniyor
    RESOLVED = "RESOLVED"
    WITHDRAWN = "WITHDRAWN"  # müşteri takip sayfasından geri çekti (sadece intake.withdraw yazar)


class TicketCategory(StrEnum):
    BILLING = "BILLING"
    PAYMENT = "PAYMENT"
    INTEGRATION = "INTEGRATION"
    ACCOUNT = "ACCOUNT"
    OTHER = "OTHER"


class Priority(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class MessageKind(StrEnum):
    CUSTOMER = "CUSTOMER"  # müşterinin yazdığı (güvenilmeyen veri)
    REPLY = "REPLY"  # müşteriye gönderilen cevap
    DRAFT = "DRAFT"  # henüz gönderilmemiş cevap taslağı
    INTERNAL_NOTE = "INTERNAL_NOTE"  # sadece ekibin gördüğü not


class ArticleKind(StrEnum):
    HELP = "HELP"  # yardım merkezi makalesi
    POLICY = "POLICY"  # iç politika (iade, SLA, KVKK...)


class ArticleSource(StrEnum):
    MANUAL = "MANUAL"  # panelde yazıldı, düzenlenebilir
    CRAWL = "CRAWL"  # yardım merkezinden tarandı (Aşama 5c), düzenlenemez; kaynak sayfa kalkınca taslağa düşer


class ArticleStatus(StrEnum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"  # sadece bunlar RAG'e girer


class RunStatus(StrEnum):
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    DONE = "DONE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"  # çalışan vazgeçti ya da müşteri talebini geri çekti


class TicketChannel(StrEnum):
    """Talebin geldiği yer (Aşama 5b): SEED örnek veri, PANEL ekip açtı, WIDGET müşteri formu,
    MAIL gelen e-posta (mail_intake.receive)."""
    SEED = "SEED"
    PANEL = "PANEL"
    WIDGET = "WIDGET"
    MAIL = "MAIL"


class SubmissionStatus(StrEnum):
    """Widget gönderimi: UNVERIFIED e-posta doğrulaması bekliyor, ACCEPTED talep açıldı,
    MERGED mevcut talebe eklendi, EXPIRED doğrulama süresi doldu."""
    UNVERIFIED = "UNVERIFIED"
    ACCEPTED = "ACCEPTED"
    MERGED = "MERGED"
    EXPIRED = "EXPIRED"


class ActionStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXECUTED = "EXECUTED"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"  # dış sisteme gitti, cevap gelmedi: insan sonuçlandırır
    CANCELLED = "CANCELLED"  # karar verilmeden görevden vazgeçildi
    UNDONE = "UNDONE"  # uygulanmıştı, geri alındı


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"


class DeliveryStatus(StrEnum):
    """Webhook teslimatı (Aşama 5a): PENDING denenecek, DELIVERED 2xx aldı, FAILED denemeler bitti / 410 / adres reddi."""
    PENDING = "PENDING"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"


class StepType(StrEnum):
    PLAN = "PLAN"
    TOOL_CALL = "TOOL_CALL"
    APPROVAL_REQUEST = "APPROVAL_REQUEST"
    FINAL = "FINAL"
    ERROR = "ERROR"


# Her durumdan gidilebilecek durumlar. Listede olmayan geçiş yasak.
# Boş küme = son durum, oradan çıkış yok.
TICKET_TRANSITIONS: dict[TicketStatus, set[TicketStatus]] = {
    TicketStatus.OPEN: {TicketStatus.IN_PROGRESS, TicketStatus.WAITING, TicketStatus.RESOLVED},
    TicketStatus.IN_PROGRESS: {TicketStatus.WAITING, TicketStatus.RESOLVED},
    TicketStatus.WAITING: {TicketStatus.IN_PROGRESS, TicketStatus.RESOLVED},
    TicketStatus.RESOLVED: set(),
    TicketStatus.WITHDRAWN: set(),  # hiçbir durumdan gidilmez: çalışan ve ajan yazamaz
}

ACTION_TRANSITIONS: dict[ActionStatus, set[ActionStatus]] = {
    ActionStatus.PENDING: {ActionStatus.APPROVED, ActionStatus.REJECTED, ActionStatus.CANCELLED},
    ActionStatus.APPROVED: {ActionStatus.EXECUTED, ActionStatus.FAILED, ActionStatus.UNKNOWN},
    ActionStatus.UNKNOWN: {ActionStatus.APPROVED, ActionStatus.EXECUTED, ActionStatus.FAILED},
    ActionStatus.REJECTED: set(),
    ActionStatus.EXECUTED: {ActionStatus.UNDONE},
    ActionStatus.FAILED: set(),
    ActionStatus.CANCELLED: set(),
    ActionStatus.UNDONE: set(),
}


def can_transition(transitions: dict, current, target) -> bool:
    return target in transitions[current]


class TenantKind(StrEnum):
    """Kiracı türü (Aşama 6a): SEED örnek şirketler (sınırsız), SIGNUP kendi kaydolan, DEMO 'Demoyu dene'
    (24 saatte silinir), TEMPLATE demo şablonu (üyesi yok)."""
    SEED = "SEED"
    SIGNUP = "SIGNUP"
    DEMO = "DEMO"
    TEMPLATE = "TEMPLATE"


class Role(StrEnum):
    """Şirket içi rol (Aşama 1b). Hiyerarşik: üst rol alttakinin her yetkisine sahip (ROLE_RANK)."""
    VIEWER = "VIEWER"  # izleyici: sadece okur
    AGENT = "AGENT"  # temsilci: talep günceller, not yazar, makale düzenler, ajan görevi başlatır
    APPROVER = "APPROVER"  # onaylayan: ajanın önerilerini onaylar/reddeder
    OWNER = "OWNER"  # sahip: şirketin her şeyi (üye ve anahtar yönetimi sonraki aşamada panelde)


ROLE_RANK = {Role.VIEWER: 0, Role.AGENT: 1, Role.APPROVER: 2, Role.OWNER: 3}


class OutboxKind(StrEnum):
    """Demo giden kutusu satırı: gönderilmeyen e-posta ya da webhook çağrısı."""
    MAIL = "MAIL"
    WEBHOOK = "WEBHOOK"


class McpAuth(StrEnum):
    """Dış MCP sunucusu kimlik modu (DECISIONS #55): TOKEN kiracının kendi sistemi (token bizden türetilir),
    NONE anahtarsız herkese açık sunucu (argümanlarda kişisel veri gönderilmez)."""
    TOKEN = "token"
    NONE = "none"
