"""Jinja ayarları ve görüntüleme filtreleri (para, tarih, limit)."""
import hashlib
import json
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.core.config import TR
from app.models.enums import ROLE_RANK, Role


def _can(principal, min_role: str) -> bool:
    """Şablonda düğme göstermek için; asıl kontrol yolda (require)."""
    return principal is not None and ROLE_RANK[principal.role] >= ROLE_RANK[Role(min_role)]


def _principal(request: Request) -> dict:
    """Her şablonda `principal`: giriş yapan kişi (üst çubuk, CSRF alanı). Giriş sayfalarında None."""
    p = getattr(request.state, "principal", None)
    return {"principal": p, "can": lambda min_role: _can(p, min_role)}


templates = Jinja2Templates(directory=Path(__file__).parent / "templates", context_processors=[_principal])
STATIC = Path(__file__).parent / "static"


@lru_cache(maxsize=64)
def _digest(name: str, mtime_ns: int) -> str:
    return hashlib.sha256((STATIC / name).read_bytes()).hexdigest()[:10]


def static_url(name: str) -> str:
    """/static/<ad>?v=<içerik özeti>: dosya değişince adres değişir, tarayıcı eski CSS/JS'i önbellekten göstermez.
    Özet dosya zamanıyla önbellekte (--reload'suz da güncel)."""
    return f"/static/{name}?v={_digest(name, (STATIC / name).stat().st_mtime_ns)}"


templates.env.globals["static_url"] = static_url


def tl(value: Decimal | int | None) -> str:
    """1199 -> '1.199 TL'"""
    if value is None:
        return "-"
    return f"{int(value):,} TL".replace(",", ".")


def dt(value: datetime | None) -> str:
    """UTC zaman -> '22.10.2026 22:25' (Türkiye saati)"""
    if value is None:
        return "-"
    return value.astimezone(TR).strftime("%d.%m.%Y %H:%M")


def limit(value: int | None) -> str:
    return "Sınırsız" if value is None else str(value)


def tojson_pretty(value) -> str:
    # Düz metin döner; Jinja kaçışlar. (Yerleşik |tojson "güvenli" işaretler, burada istemiyoruz.)
    return json.dumps(value, ensure_ascii=False, indent=1)


templates.env.filters.update(tl=tl, dt=dt, limit=limit, tojson_pretty=tojson_pretty)

# Etiketlerin Türkçesi şablonlarda tek yerden gelsin.
LABELS = {
    "OPEN": "Açık", "IN_PROGRESS": "İşlemde", "WAITING": "Beklemede", "RESOLVED": "Çözüldü",
    "WITHDRAWN": "Geri çekildi", "CANCELLED": "Vazgeçildi", "UNDONE": "Geri alındı",
    "BILLING": "Fatura", "PAYMENT": "Ödeme", "INTEGRATION": "Entegrasyon",
    "ACCOUNT": "Hesap", "OTHER": "Diğer",
    "LOW": "Düşük", "MEDIUM": "Orta", "HIGH": "Yüksek",
    "CUSTOMER": "Müşteri", "REPLY": "Cevap", "DRAFT": "Taslak cevap",
    "INTERNAL_NOTE": "İç not",
    "HELP": "Yardım", "POLICY": "İç politika", "PUBLISHED": "Yayında",
    "WAITING_APPROVAL": "Onay bekliyor", "DONE": "Tamamlandı", "FAILED": "Başarısız",
    "RUNNING": "Çalışıyor", "APPROVED": "Onaylandı", "EXECUTED": "Uygulandı", "REJECTED": "Reddedildi",
    "UNKNOWN": "Sonuç belirsiz (yeni panelden sonuçlandırın)",
}
templates.env.filters["label"] = lambda v: LABELS.get(str(v), str(v))
templates.env.filters["sha256"] = lambda v: hashlib.sha256(str(v).encode()).hexdigest()  # taslak sürüm parmak izi


def render_error(request: Request, status: int, message: str):
    return templates.TemplateResponse(request, "error.html",
                                      {"status": status, "message": message},
                                      status_code=status)
