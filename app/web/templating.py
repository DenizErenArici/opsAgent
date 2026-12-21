"""Jinja ayarları ve görüntüleme filtreleri (para, tarih, limit)."""
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.core.config import TR

def _principal(request: Request) -> dict:
    """Her şablonda `principal`: giriş yapan kişi (üst çubuk, CSRF alanı). Giriş sayfalarında None."""
    return {"principal": getattr(request.state, "principal", None)}


templates = Jinja2Templates(directory=Path(__file__).parent / "templates", context_processors=[_principal])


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
    "BILLING": "Fatura", "PAYMENT": "Ödeme", "INTEGRATION": "Entegrasyon",
    "ACCOUNT": "Hesap", "OTHER": "Diğer",
    "LOW": "Düşük", "MEDIUM": "Orta", "HIGH": "Yüksek",
    "CUSTOMER": "Müşteri", "REPLY": "Temsilci", "DRAFT": "Taslak cevap",
    "INTERNAL_NOTE": "İç not",
    "HELP": "Yardım", "POLICY": "İç politika", "PUBLISHED": "Yayında",
    "WAITING_APPROVAL": "Onay bekliyor", "DONE": "Tamamlandı", "FAILED": "Başarısız",
    "RUNNING": "Çalışıyor",
}
templates.env.filters["label"] = lambda v: LABELS.get(str(v), str(v))


def render_error(request: Request, status: int, message: str):
    return templates.TemplateResponse(request, "error.html",
                                      {"status": status, "message": message},
                                      status_code=status)
