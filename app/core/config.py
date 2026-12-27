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
# Varsayılan yok: şifre koda/repoya yazılmaz; .env eksikse açık hata.
if not os.environ.get("DATABASE_URL"):
    raise RuntimeError("DATABASE_URL yok. .env.example'ı .env olarak kopyalayıp doldur.")
DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://", 1)
# Kiracı yalıtımı (Aşama 1a, DECISIONS #40): DATABASE_URL uygulama rolü (opsagent_app, RLS'e takılır);
# OWNER_DATABASE_URL tablo sahibi (ops): sadece migration, seed ve testlerin veri yüklemesi. Uygulama
# (panel, API, worker, MCP) sahip rolünü hiç kullanmaz; o yüzden burada zorunlu değil.
OWNER_DATABASE_URL = (os.environ.get("OWNER_DATABASE_URL", "").strip()
                      .replace("postgresql://", "postgresql+psycopg://", 1)) or None
TENANT_SETTING = "app.tenant_id"  # Postgres oturum ayarı: RLS politikası ve tenant_id varsayılanı okur
MCP_TENANT = os.environ.get("MCP_TENANT", "").strip()

# ---------- Kimlik ve güvenlik (Aşama 1b) ----------
# Giriş kodlarının HMAC anahtarı. Boşsa kod üreten/doğrulayan ilk çağrı hata verir (services/auth.py).
SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()
MAILER = os.environ.get("MAILER", "console").strip()  # console | fake | smtp
BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:8010").strip().rstrip("/")
# Host başlığı bu listede değilse 400 (Host header injection). E-postadaki adres BASE_URL'den.
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "127.0.0.1,localhost").split(",") if h.strip()]
# X-Forwarded-For / CF-Connecting-IP sadece bu adreslerden gelen istekte okunur (app/core/netsec.py).
# Kiracı başına saatlik ajan görevi sınırı (yük testinde yükselt).
AGENT_RUNS_PER_HOUR = int(os.environ.get("AGENT_RUNS_PER_HOUR", "60") or 60)
TRUSTED_PROXIES = {h.strip() for h in os.environ.get("TRUSTED_PROXIES", "").split(",") if h.strip()}
SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587") or 587)
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
MAIL_FROM = os.environ.get("MAIL_FROM", "").strip()
CODE_TTL = timedelta(minutes=10)
CODE_MAX_ATTEMPTS = 5
SESSION_IDLE = timedelta(hours=2)  # hareketsizlik (seçim, Claude: spec süre vermiyor)
SESSION_ABSOLUTE = timedelta(hours=12)  # girişten sonra en fazla
# Aşama 6a sınırları (spec: 20 / 10 / saatte 3 / 50 / 24 saat / 7 gün)
AGENT_RUNS_PER_DAY_SIGNUP = 20
AGENT_RUNS_PER_DAY_DEMO = 10
DEMO_PER_IP = (3, timedelta(hours=1))
DEMO_MAX_ACTIVE = 50
DEMO_TTL = timedelta(hours=24)
# Demoda MCP ve tarayıcının gidebileceği örnek sunucular (examples/billing_mcp --no-auth, examples/help_site).
# Köken (şema+host+port) birebir, yol önek; yerel http için .env EGRESS_ALLOW_HTTP_LOCAL=1 yine gerekir.
DEMO_EGRESS_ALLOW = ("http://127.0.0.1:8050/mcp", "http://127.0.0.1:8040/")
DEMO_EMAIL_DOMAIN = "demo.invalid"  # .invalid hiç var olmayacak (RFC 2606): demo hesapları sahte, giriş yapmaz
INVITE_TTL = timedelta(days=7)


# OLLAMA_NUM_GPU: GPU'ya konacak katman sayısı (boş = Ollama karar verir, hepsi GPU'da). Dizüstü
# GPU'da uzun eval ekranı titretti (13 Aralık); daha az katman = daha az GPU belleği/yükü, daha yavaş.
# Açılışta okunur: bozuk değer her run'ı sessizce MODEL_ERROR yapacağına burada hata verir.
_num_gpu = os.environ.get("OLLAMA_NUM_GPU", "").strip()
if _num_gpu and not _num_gpu.isdigit():
    raise RuntimeError(f"OLLAMA_NUM_GPU sayı olmalı (ör. 20) ya da boş; verilen: {_num_gpu!r}")
OLLAMA_NUM_GPU = int(_num_gpu) if _num_gpu else None


def _unit_float(name: str, raw: str, default: float | None) -> float | None:
    """0-1 arası eşik ayarı; boşsa varsayılan. Bozuk değer açılışta hata verir (OLLAMA_NUM_GPU gibi)."""
    raw = raw.strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        value = -1.0
    if not 0 <= value <= 1:
        raise RuntimeError(f"{name} 0 ile 1 arasında bir sayı olmalı ya da boş; verilen: {raw!r}")
    return value


# Injection ön sınıflandırıcı eşiği (app/agent/injection_guard.py). 0.05: eval/classifier_eval.py tune
# bölmesinde kuralla seçildi (yanlış alarm <= %2 iken en yüksek duyarlılık); puanlar iki uçta (DECISIONS #35).
INJECTION_THRESHOLD = _unit_float("INJECTION_THRESHOLD", os.environ.get("INJECTION_THRESHOLD", ""), 0.05)
# Cevaplanabilirlik kapısı (app/services/docs.py::search): en iyi reranker puanı bunun altındaysa sonuç
# yok. Boş = kapalı. Reranker kapalıyken etkisiz. Değer eval/search_eval.py --sweep ile seçildi.
ANSWERABLE_MIN = _unit_float("ANSWERABLE_MIN", os.environ.get("ANSWERABLE_MIN", ""), None)


def ollama_options(**extra) -> dict:
    """Ollama istek seçenekleri. Ajan ve reranker aynı modeli aynı değerle çağırmalı:
    num_gpu farklı gelirse Ollama modeli yeniden yükler."""
    opts = dict(extra)
    if OLLAMA_NUM_GPU is not None:
        opts["num_gpu"] = OLLAMA_NUM_GPU
    return opts
