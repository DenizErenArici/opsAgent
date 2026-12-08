"""Uygulama ayarları ve sentetik dünyanın sabitleri."""
import os
from datetime import date, timedelta, timezone

from dotenv import load_dotenv

load_dotenv()  # .env dosyasındaki değişkenleri ortama yükler

# Simülasyonun "bugünü". Veri bu tarihe göre üretilecek; model de bu tarihi bilmeli.
# date.today() kullanmıyoruz: yarın çalıştırınca "süresi doldu mu?" cevapları değişmesin.
TODAY = date(2026, 11, 10)

# Türkiye 2016'dan beri sabit UTC+3 (yaz saati yok). zoneinfo yok: Windows'ta tzdata paketi ister.
TR = timezone(timedelta(hours=3), "TRT")

# SQLAlchemy hangi sürücüyü kullanacağını adresten anlar: "+psycopg" = psycopg 3.
DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://ops:ops@localhost:5432/opsagent"
).replace("postgresql://", "postgresql+psycopg://", 1)
