"""Ayrı test veritabanı (DECISIONS #68): testler geliştirme DB'sinde değil <ad>_test'te koşar.

Neden: conftest.db her testte TRUNCATE ... CASCADE yapıyor (rollback'li); veri kaybolmasa da tablolar
test boyunca kilitli kalıyordu, eval/worker/panel testle aynı anda çalışamıyordu.
"""
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import errors, sql
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parent.parent


def to_test_url(url: str) -> str:
    """Aynı sunucu, kullanıcı, şifre; veritabanı adı <ad>_test (zaten öyleyse aynen)."""
    u = make_url(url)
    name = u.database if u.database.endswith("_test") else f"{u.database}_test"
    return u.set(database=name).render_as_string(hide_password=False)


def require_test_db(url: str) -> None:
    """Güvenlik kilidi: testler TRUNCATE yapar; adı _test ile bitmeyen veritabanında başlamaz."""
    u = make_url(url).set(drivername="postgresql+psycopg")
    # Sürücüye giden asıl ad: '?dbname=' yoldaki adı ezer, u.database'e bakmak yetmez.
    name = u.get_dialect()().create_connect_args(u)[1].get("dbname", "")
    if not name.endswith("_test"):
        raise RuntimeError(f"Testler sadece adı _test ile biten veritabanında koşar; verilen: {name!r}")


def prepare(owner_url: str) -> None:
    """Test veritabanı yoksa oluşturur, migration'ları head'e çeker (zaten head'deyse etkisiz)."""
    require_test_db(owner_url)
    u = make_url(owner_url).set(drivername="postgresql")
    with psycopg.connect(u.set(database="postgres").render_as_string(hide_password=False),
                         autocommit=True, connect_timeout=3) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (u.database,)).fetchone():
            try:
                conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(u.database)))
            except errors.DuplicateDatabase:
                pass  # aynı anda başlayan ikinci pytest oluşturmuş
    # ini dosyası verilmez: alembic.ini'nin logging bölümü testlerin log ayarını ezmesin.
    # Adres migrations/env.py'de OWNER_DATABASE_URL'den okunur (conftest test adresine çevirdi).
    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")
