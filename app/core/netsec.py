"""Ağ tarafı güvenlik yardımcıları (spec §6.3-6.4): istemci IP'si, CSRF karşılaştırması, log temizleme."""
import hmac
import logging
import re

from app.core import config


def same_token(expected: str | None, got: str | None) -> bool:
    """CSRF token karşılaştırması. Sabit süreli (compare_digest): yanıt süresinden doğru
    karakter sayısı tahmin edilemez. Biri boşsa eşleşme yok (boş == boş kabul edilmez)."""
    if not expected or not got:
        return False
    return hmac.compare_digest(expected.encode(), got.encode())


def client_ip(request) -> str:
    """Hız sınırının IP'si. X-Forwarded-For / CF-Connecting-IP başlıklarını herkes yazabilir; sadece
    bağlantı güvenilen bir vekilden (TRUSTED_PROXIES, canlıda Cloudflare tüneli) geliyorsa okunur.
    Yoksa saldırgan her istekte başka IP yazıp sınırı atlatırdı."""
    if request.client is None:
        return "unknown"
    peer = request.client.host
    if peer not in config.TRUSTED_PROXIES:
        return peer
    if cf := request.headers.get("cf-connecting-ip"):
        return cf.strip()
    if xff := request.headers.get("x-forwarded-for"):
        return xff.split(",")[-1].strip()  # ilk öğeleri istemci yazar; son öğeyi vekil ekler
    return peer


_PATTERNS = [
    (re.compile(r"oa_[A-Za-z0-9]{4,16}_[A-Za-z0-9_-]{8,}"), "oa_***"),  # API anahtarı
    (re.compile(r"(?i)(authorization:\s*)([^;\n]+)"), r"\1***"),
    (re.compile(r"(?i)(cookie:\s*)([^\n]+)"), r"\1***"),
]


class RedactFilter(logging.Filter):
    """Log satırında anahtar ya da kimlik başlığı varsa maskeler (loopforge redaction dersi).
    Giriş kodu hiç loglanmaz (konsol gönderici stdout'a yazar); bu filtre ikinci emniyet."""

    def filter(self, record: logging.LogRecord) -> bool:
        # Şablon ve argümanlar ayrı maskelenir; args yapısı korunur (uvicorn'un erişim biçimleyicisi
        # args'ı parçalara açar: None yaparsak her istekte "Logging error" basılır).
        record.msg = _redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(_redact(a) for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: _redact(v) for k, v in record.args.items()}
        return True


def _redact(value):
    if not isinstance(value, str):
        return value
    for pattern, repl in _PATTERNS:
        value = pattern.sub(repl, value)
    return value


def install_log_redaction() -> None:
    """Filtre handler'lara takılır: logger'a takılan filtre alt logger'ların (opsagent.worker gibi)
    kayıtlarını görmez, handler hepsini görür. Uygulama açılışında (uvicorn handler'ları kurulduktan
    sonra) çağrılır."""
    f = RedactFilter()
    for name in ("", "uvicorn", "uvicorn.access", "uvicorn.error"):
        for handler in logging.getLogger(name).handlers:
            if not any(isinstance(x, RedactFilter) for x in handler.filters):
                handler.addFilter(f)
