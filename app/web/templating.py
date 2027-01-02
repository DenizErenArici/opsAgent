"""Jinja ayarları ve görüntüleme filtreleri (tarih)."""
import hashlib
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.core.config import TR


templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
STATIC = Path(__file__).parent / "static"


@lru_cache(maxsize=64)
def _digest(name: str, mtime_ns: int) -> str:
    return hashlib.sha256((STATIC / name).read_bytes()).hexdigest()[:10]


def static_url(name: str) -> str:
    """/static/<ad>?v=<içerik özeti>: dosya değişince adres değişir, tarayıcı eski CSS/JS'i önbellekten göstermez.
    Özet dosya zamanıyla önbellekte (--reload'suz da güncel)."""
    return f"/static/{name}?v={_digest(name, (STATIC / name).stat().st_mtime_ns)}"


templates.env.globals["static_url"] = static_url


def dt(value: datetime | None) -> str:
    """UTC zaman -> '22.10.2026 22:25' (Türkiye saati)"""
    if value is None:
        return "-"
    return value.astimezone(TR).strftime("%d.%m.%Y %H:%M")


templates.env.filters["dt"] = dt


def render_error(request: Request, status: int, message: str):
    return templates.TemplateResponse(request, "error.html",
                                      {"status": status, "message": message},
                                      status_code=status)
