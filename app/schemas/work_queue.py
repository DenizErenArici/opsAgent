from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Kind = Literal["action", "draft", "run"]


class ClaimOut(BaseModel):
    by: str
    at: datetime
    mine: bool


class WorkItem(BaseModel):
    kind: Kind
    id: str
    ticket_id: int | None
    run_id: str | None
    title: str  # talep konusu, öneri hedefi ya da görev metni: güvenilmeyen veri, düz metin gösterilir
    detail: str
    created_at: datetime
    channel: str | None
    priority: str | None  # talebin önceliği; talepsiz işte yok
    claim: ClaimOut | None


class BoardOut(BaseModel):
    items: list[WorkItem]
    more: bool


class ClaimIn(BaseModel):
    take_over: bool = False
