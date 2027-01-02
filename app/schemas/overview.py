from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel


class DayRuns(BaseModel):
    day: date
    done: int
    waiting: int
    failed: int
    running: int


class QueueItem(BaseModel):
    kind: Literal["action", "draft"]
    id: str
    ticket_id: int | None
    run_id: str | None
    title: str
    detail: str
    created_at: datetime
    channel: str | None = None  # talebin geldiği kanal (SEED/PANEL/WIDGET); talepsiz öneride yok
    priority: str | None = None


class Funnel(BaseModel):
    runs: int
    proposed: int
    approved: int  # insan onayladı (uygulandı ya da uygulanırken hata verdi)
    executed: int
    failed: int
    undone: int  # uygulanmıştı, geri alındı (executed'a sayılmaz)
    rejected: int
    pending: int


class ToolUse(BaseModel):
    name: str
    calls: int
    median_ms: int | None
    errors: int


class TopicCount(BaseModel):
    category: str
    count: int  # aralıkta gelen talep
    open: int  # bunlardan hâlâ açık olan
    prev: int | None  # aynı uzunluktaki önceki dönemde gelen; tümünde yok


class ArticleUse(BaseModel):
    id: int
    title: str
    retrieved: int  # aralıkta bu makaleyi arama sonucu olarak getiren run sayısı
    cited: int  # cevabında bu makaleyi kaynak gösteren run sayısı


class OverviewOut(BaseModel):
    range_days: int | None  # 7/30/90; None = tümü
    getting_started: bool  # şirkette talep ve makale yok (yeni kayıt)
    pending_approvals: int
    open_tickets: int
    runs: int
    runs_prev: int | None  # aynı uzunluktaki önceki dönem; tümünde yok
    approval_wait_minutes: float | None  # aralıkta karar verilen işlemlerin ortanca bekleme süresi
    runs_by_day: list[DayRuns]
    queue: list[QueueItem]
    heat: list[list[int]]  # 7 gün (Pzt=0) × 24 saat, yerel saat (Europe/Istanbul)
    topics: list[TopicCount]  # en çok talep gelen kategoriler
    funnel: Funnel
    tools: list[ToolUse]
    waits: list[float]  # aralıkta karar verilen işlemlerin bekleme süreleri (dk)
    articles: list[ArticleUse]  # en çok getirilen makaleler
