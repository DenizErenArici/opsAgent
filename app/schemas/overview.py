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


class HeatDay(BaseModel):
    day: date
    hours: list[int]  # 24 saat, yerel saat (Europe/Istanbul)


class Funnel(BaseModel):
    runs: int
    proposed: int
    approved: int  # insan onayladı (uygulandı ya da uygulanırken hata verdi)
    executed: int
    failed: int
    rejected: int
    pending: int


class ToolUse(BaseModel):
    name: str
    calls: int
    median_ms: int | None
    errors: int


class OverviewOut(BaseModel):
    pending_approvals: int
    open_tickets: int
    runs_7d: int
    runs_prev_7d: int
    approval_wait_minutes: float | None  # son 7 günde karar verilen işlemlerin ortanca bekleme süresi
    runs_by_day: list[DayRuns]
    queue: list[QueueItem]
    heat: list[HeatDay]
    funnel: Funnel
    tools: list[ToolUse]
    waits: list[float]  # son 7 günde karar verilen işlemlerin bekleme süreleri (dk)
