"""Hız sınırı (spec §6.3: kod gönderimine e-posta ve IP başına; §6.13: ajan görevi sınırı).

Arayüz tek fonksiyon: hit(anahtar, sınır, pencere) -> izin var mı. Şimdilik Postgres uygulaması
(kullanıcı kararı 19 Aralık): bu yükte (giriş ve ajan görevi, dakikada birkaç yazma) yeterli, Redis
"yok" kararıyla (Faz A) uyumlu, birden çok süreç aynı sayacı görür. Redis uygulaması aynı arayüzle
yol haritasında planlı (CLAUDE.md): istek başına IP sınırı gerekirse, ölçümden sonra.
"""
from datetime import timedelta
from typing import Protocol

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import config

# (sınır, pencere). Değerler seçim (Claude): spec rakam vermiyor.
CODE_PER_EMAIL = (5, timedelta(minutes=15))
CODE_PER_IP = (20, timedelta(minutes=15))
VERIFY_PER_IP = (30, timedelta(minutes=15))
# Çok IP'li kaba kuvvete karşı: 6 hane, e-posta başına saatte 10 deneme (kurbanı kilitleyebilir: KNOWN_GAPS).
VERIFY_PER_EMAIL = (10, timedelta(hours=1))
# Herkese açık widget formu (Aşama 5b, spec §6.1/§6.5; sabit, .env yok).
FORM_PER_IP = (5, timedelta(hours=1))
FORM_PER_EMAIL = (10, timedelta(days=1))
SUGGEST_PER_IP = (60, timedelta(hours=1))
IMPORT_FILES_PER_TENANT = (200, timedelta(hours=1))  # dosya okumak işlemci ister (önizleme + kayıt ayrı sayılır)
AGENT_RUNS_PER_TENANT = (config.AGENT_RUNS_PER_HOUR, timedelta(hours=1))


def daily_agent_limit(kind: str) -> int | None:
    """Kiracı türüne göre günlük ajan görevi sınırı (Aşama 6a). Örnek şirketler ve şablon sınırsız."""
    return {"SIGNUP": config.AGENT_RUNS_PER_DAY_SIGNUP, "DEMO": config.AGENT_RUNS_PER_DAY_DEMO}.get(str(kind))


class RateLimiter(Protocol):
    def hit(self, key: str, limit: int, window: timedelta) -> bool: ...


# Sabit pencere, tek ifade: okuma ve artırma aynı satır kilidinde (iki istek aynı anda gelse de
# sayaç atlanmaz). Pencere dolmuşsa sayaç 1'den başlar.
_HIT = text("""
    INSERT INTO rate_limits (key, window_start, count) VALUES (:k, now(), 1)
    ON CONFLICT (key) DO UPDATE SET
      count = CASE WHEN rate_limits.window_start < now() - :w THEN 1 ELSE rate_limits.count + 1 END,
      window_start = CASE WHEN rate_limits.window_start < now() - :w THEN now()
                          ELSE rate_limits.window_start END
    RETURNING count
""")


class PostgresRateLimiter:
    def __init__(self, s: Session):
        self.s = s

    def hit(self, key: str, limit: int, window: timedelta) -> bool:
        return self.s.scalar(_HIT, {"k": key, "w": window}) <= limit


def purge_expired(s: Session, older_than: timedelta) -> int:
    """Pencereleri çoktan bitmiş satırları siler (tablo sonsuz büyümesin). Çağrı yeri: worker.housekeeping (saatlik)."""
    return s.execute(text("DELETE FROM rate_limits WHERE window_start < now() - :w"), {"w": older_than}).rowcount
