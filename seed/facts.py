"""Defterix dünyasının sabit gerçekleri. Üreteç ve makaleler buradan okur.

Bir fiyat ya da süre sadece burada yazılı; makaleler f-string ile buradan aldığı için
iki makale birbiriyle çelişemez (RAG'in yanlış kaynak göstermesini önler).
"""
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

from app.core.config import TODAY

SEED = 42
N_CUSTOMERS = 200
N_TICKETS = 300
WINDOW_DAYS = 60  # talepler son 60 güne yayılır

# Simülasyonun "şimdi"si: TODAY sabah 09:00 UTC. Üretilen her tarih bundan önce.
NOW = datetime.combine(TODAY, time(9, 0), tzinfo=timezone.utc)
# Müşteriler bu aralıkta kaydolur; en geç kayıt bile ilk talepten önce.
CUSTOMERS_FROM = datetime(2025, 1, 1, tzinfo=timezone.utc)
CUSTOMERS_UNTIL = NOW - timedelta(days=WINDOW_DAYS + 1)

# Case §3.2. None = sınırsız.
PLANS = [
    {"id": 1, "code": "STARTER", "name": "Başlangıç", "monthly_price": Decimal("199"),
     "invoice_limit": 50, "user_limit": 1, "perks": "E-posta desteği"},
    {"id": 2, "code": "PRO", "name": "Pro", "monthly_price": Decimal("449"),
     "invoice_limit": 500, "user_limit": 5, "perks": "E-fatura entegrasyonu"},
    {"id": 3, "code": "ENTERPRISE", "name": "Kurumsal", "monthly_price": Decimal("1199"),
     "invoice_limit": None, "user_limit": None, "perks": "Öncelikli destek + API erişimi"},
]
PLAN_BY_CODE = {p["code"]: p for p in PLANS}

# Case "kabaca %60/%30/%10" diyor; tam sayı veriyoruz ki test kesin olsun.
PLAN_COUNTS = {"STARTER": 120, "PRO": 60, "ENTERPRISE": 20}

# Case'te yok, biz seçtik (plan onayında kabul edildi).
REFUND_DAYS = 14
SLA_HOURS = {"STARTER": 48, "PRO": 24, "ENTERPRISE": 4}
