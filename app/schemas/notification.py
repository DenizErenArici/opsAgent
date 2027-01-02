from datetime import datetime

from pydantic import AwareDatetime, BaseModel


class NotificationOut(BaseModel):
    id: str
    kind: str  # APPROVAL | DRAFT | UNKNOWN | HIGH | RUN_DONE | RUN_FAILED | WEBHOOK_OFF | CRAWL_FAILED
    at: datetime
    title: str | None  # talep konusu ya da görev metni: güvenilmeyen veri, düz metin gösterilir
    tool: str | None
    ticket_id: int | None
    run_id: str | None
    unread: bool


class FeedOut(BaseModel):
    items: list[NotificationOut]
    unread: int


class SeenIn(BaseModel):
    until: AwareDatetime
