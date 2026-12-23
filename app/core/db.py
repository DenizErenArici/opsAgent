"""Veritabanı bağlantısı. Adres değişirse sadece config.py değişir.

İki rol (Aşama 1a): `engine` uygulama rolü (RLS'e takılır), `owner_engine` tablo sahibi (migration,
seed, test verisi yükleme). Uygulama kodu sahip motorunu kullanmaz.
"""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from .config import DATABASE_URL, OWNER_DATABASE_URL
from .tenancy import set_tenant, tenant_id_by_slug  # olay dinleyicileri (kiracı bağlamı) burada kaydolur



def _reset_tenant(dbapi_connection, connection_record, reset_state) -> None:
    """Havuza dönen bağlantıda kiracı ayarını sıfırla (1a inceleme #4). set_tenant transaction'a
    özel yazar (SET LOCAL); biri oturum düzeyinde yazarsa ayar bağlantıda kalır ve sonraki kiracısız
    oturum 0 satır yerine o kiracıyı görürdü. RESET'ten sonra commit: rollback onu geri alırdı."""
    dbapi_connection.rollback()  # varsayılan sıfırlamanın yaptığı (açık transaction kapanır)
    dbapi_connection.execute("RESET app.tenant_id")
    dbapi_connection.commit()


def install_pool_reset(e) -> None:
    event.listen(e, "reset", _reset_tenant)


# Havuz (10 + 30) ≥ kabul kapısı (app/core/admission.py, 40): içerideki her istek bağlantı bulur.
# shortcut: süreç başına 40 bağlantı; birden çok uvicorn süreci Postgres max_connections'ı (100) aşarsa PgBouncer.
engine = create_engine(DATABASE_URL, pool_size=10, max_overflow=30)
install_pool_reset(engine)
# Session = bir iş birimi: içindeki değişiklikler commit'te birlikte yazılır ya da hiç yazılmaz.
SessionLocal = sessionmaker(engine)
owner_engine = create_engine(OWNER_DATABASE_URL) if OWNER_DATABASE_URL else None


def require_owner_engine():
    """Sahip rolü gereken araçlar (seed, testler) için: .env'de yoksa açık hata."""
    if owner_engine is None:
        raise RuntimeError("OWNER_DATABASE_URL yok: .env'e tablo sahibi (ops) adresini ekle.")
    return owner_engine


def tenant_session(tenant_id: int) -> Session:
    """Uygulama rolüyle, kiracısı kurulmuş oturum. Oturum açan her yer (istek, worker, MCP, eval)
    bunu ya da set_tenant'ı kullanır; kiracısız oturum hiçbir kiracı verisini görmez."""
    s = SessionLocal()
    set_tenant(s, tenant_id)
    return s


def tenant_session_by_slug(slug: str) -> Session:
    """Komut satırı araçları (eval, loadtest) için: kiracı --tenant slug'ıyla seçilir.
    Bilinmeyen slug NotFoundError verir (sessizce boş veriyle koşmaz)."""
    s = SessionLocal()
    try:
        set_tenant(s, tenant_id_by_slug(s, slug))
    except Exception:
        s.close()
        raise
    return s
