"""Defterix dünyasının sabit gerçekleri. Üreteç ve makaleler buradan okur.

Bir fiyat ya da süre sadece burada yazılı; makaleler f-string ile buradan aldığı için
iki makale birbiriyle çelişemez (RAG'in yanlış kaynak göstermesini önler).
"""
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

from app.core.config import TODAY

SEED = 42
# Kiracı satırı (tenants tablosu). Migration aynı satırı yazar; seed TRUNCATE sonrası yeniden yazar.
DEFTERIX_TENANT = {"id": 1, "slug": "defterix", "name": "Defterix",
                   "description": "küçük işletmeler için bulut ön muhasebe"}
# Panel kullanıcıları (Aşama 1b). example.com: gerçek posta kutusuna gitmez (RFC 2606).
# danisman@ iki şirkette üye: "tek hesap, çok şirket" örneği (Rezervix tarafı seed/rezervix.py).
DEFTERIX_MEMBERS = [
    ("sahip@example.com", "Selin Sahip", "OWNER"),
    ("onay@example.com", "Onur Onaylayan", "APPROVER"),
    ("temsilci@example.com", "Tamer Temsilci", "AGENT"),
    ("izleyici@example.com", "İpek İzleyici", "VIEWER"),
    ("danisman@example.com", "Deniz Danışman", "AGENT"),
]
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


@dataclass(frozen=True)
class Profile:
    """Veri boyutu. small = geliştirme/test (bugünkü veri), large = ölçek ölçümü (Faz B)."""
    name: str
    n_customers: int
    n_tickets: int
    window_days: int  # talepler son kaç güne yayılır
    n_filler_articles: int  # 35 çekirdek makaleye eklenen rakamsız dağıtıcı makale

    @property
    def plan_counts(self) -> dict[str, int]:
        """PLAN_COUNTS oranı (120:60:20); yuvarlama artığı Başlangıç'a."""
        counts = {c: n * self.n_customers // N_CUSTOMERS for c, n in PLAN_COUNTS.items()}
        counts["STARTER"] += self.n_customers - sum(counts.values())
        return counts

    @property
    def customers_until(self) -> datetime:
        return NOW - timedelta(days=self.window_days + 1)


PROFILES = {
    "small": Profile("small", N_CUSTOMERS, N_TICKETS, WINDOW_DAYS, 0),
    # 60 gün yerine 365: yoksa günde ~1600 talep düşer, gerçekçi değil.
    "large": Profile("large", 10_000, 100_000, 365, 465),
    # SaaS ölçek profilinde klon kiracı başına (Aşama 1c): 998 × 900 + Defterix large ≈ 1M talep.
    "tenant": Profile("tenant", 90, 900, 365, 0),
}

# Case'te yok, biz seçtik (plan onayında kabul edildi).
REFUND_DAYS = 14
SLA_HOURS = {"STARTER": 48, "PRO": 24, "ENTERPRISE": 4}
