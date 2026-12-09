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


class ArticleStatus(StrEnum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"  # sadece bunlar RAG'e girer


class RunStatus(StrEnum):
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    DONE = "DONE"
    FAILED = "FAILED"


class ActionStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXECUTED = "EXECUTED"
    FAILED = "FAILED"


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    DONE = "DONE"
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
}

ACTION_TRANSITIONS: dict[ActionStatus, set[ActionStatus]] = {
    ActionStatus.PENDING: {ActionStatus.APPROVED, ActionStatus.REJECTED},
    ActionStatus.APPROVED: {ActionStatus.EXECUTED, ActionStatus.FAILED},
    ActionStatus.REJECTED: set(),
    ActionStatus.EXECUTED: set(),
    ActionStatus.FAILED: set(),
}


def can_transition(transitions: dict, current, target) -> bool:
    return target in transitions[current]
