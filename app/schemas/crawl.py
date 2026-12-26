"""Ayarlar > Bilgi kaynağı şemaları (Aşama 5c). Sınırlar veritabanındaki CHECK'lerle aynı."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CrawlIn(BaseModel):
    start_url: str = Field(min_length=8, max_length=500)  # güvenlik kontrolü serviste (egress.check_url)
    active: bool = True
    max_pages: int = Field(200, ge=1, le=1000)
    max_depth: int = Field(3, ge=0, le=5)
    interval_days: int = Field(7, ge=1, le=30)


class CrawlOut(CrawlIn):
    model_config = ConfigDict(from_attributes=True)

    last_started_at: datetime | None
    last_finished_at: datetime | None
    last_status: str | None
    last_error: str | None
    pages_seen: int
    pages_changed: int
    pages_removed: int


class Queued(BaseModel):
    queued: bool
