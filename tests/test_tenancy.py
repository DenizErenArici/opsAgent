"""Kiracı bağlamı (Aşama 1a, Task 2): iki katman (ORM filtresi + RLS), fail-closed.

Gerçek uygulama rolü bağlantıları (oturum başında commit'lenen seed, kiracı 1); kiracı 2 boş olabilir.
"""
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.core.db import SessionLocal, tenant_session
from app.core.tenancy import current_tenant, set_tenant, tenant_id_by_slug
from app.models.tables import Ticket
from app.services import jobs


def _count_tickets(s) -> int:
    return s.scalar(select(func.count()).select_from(Ticket))


def test_no_tenant_sees_nothing(tenant2):  # Review Focus 1: hata değil, sıfır satır
    with SessionLocal() as s:
        assert _count_tickets(s) == 0
    with tenant_session(1) as s:
        assert _count_tickets(s) > 0  # boşluk veri yokluğundan değil


def test_raw_sql_is_filtered_by_rls(tenant2):  # Review Focus 2: ORM'i atlayan sorgu
    with tenant_session(1) as s:
        own = s.scalar(text("SELECT count(*) FROM tickets"))
        other = s.scalar(text("SELECT count(*) FROM tickets WHERE tenant_id = 2"))
    with tenant_session(2) as s:
        foreign = s.scalar(text("SELECT count(*) FROM tickets WHERE tenant_id = 1"))
    assert own > 0 and foreign == 0
    assert own == _owner_count(1) and other == 0


def _owner_count(tenant_id: int) -> int:
    from app.core.db import require_owner_engine
    with require_owner_engine().connect() as c:
        return c.scalar(text("SELECT count(*) FROM tickets WHERE tenant_id = :t"), {"t": tenant_id})


def test_orm_filter_without_rls(owner_session, tenant2):  # katman 1 tek başına (sahip RLS'i atlar)
    set_tenant(owner_session, 2)
    assert owner_session.scalars(select(Ticket).where(Ticket.tenant_id == 1).limit(1)).all() == []
    set_tenant(owner_session, 1)
    assert owner_session.scalars(select(Ticket).limit(1)).all()


def test_insert_without_tenant_fails(postgres):  # Review Focus 3
    with SessionLocal() as s, pytest.raises(IntegrityError):
        jobs.enqueue(s, "reindex_article", {"article_id": 1})


def test_insert_with_tenant_gets_tenant_id(postgres):
    with tenant_session(1) as s:
        job = jobs.enqueue(s, "reindex_article", {"article_id": 1})
        s.refresh(job)
        assert job.tenant_id == 1
        s.rollback()


def test_context_survives_commit(postgres):
    with tenant_session(1) as s:
        s.commit()
        assert s.scalar(text("SELECT current_setting('app.tenant_id', true)")) == "1"
        assert current_tenant(s) == 1


def test_tenant_id_by_slug(postgres):
    with SessionLocal() as s:
        assert tenant_id_by_slug(s, "defterix") == 1
        from app.core.errors import NotFoundError
        with pytest.raises(NotFoundError):
            tenant_id_by_slug(s, "yok-boyle-kiraci")


def test_tenant_session_by_slug(tenant2):
    # Komut satırı araçları (eval, loadtest) kiracıyı --tenant slug'ıyla seçer.
    from app.core.db import tenant_session_by_slug

    with tenant_session_by_slug("rezervix") as s:
        assert s.scalar(text("SELECT current_setting('app.tenant_id', true)")) == "2"


def test_pool_reset_clears_session_level_tenant(postgres):
    # 1a inceleme #4: biri oturum düzeyinde (is_local=false) kiracı yazarsa ayar havuzdaki bağlantıda
    # kalır, sonraki kiracısız oturum 0 satır yerine o kiracıyı görür. Havuza dönüşte sıfırlanmalı.
    from sqlalchemy import create_engine

    from app.core.config import DATABASE_URL
    from app.core.db import install_pool_reset

    e = create_engine(DATABASE_URL, pool_size=1, max_overflow=0)
    install_pool_reset(e)
    try:
        with e.connect() as c:
            c.execute(text("SELECT set_config('app.tenant_id', '2', false)"))
            c.commit()
        with e.connect() as c:
            assert c.scalar(text("SELECT current_setting('app.tenant_id', true)")) in ("", None)
    finally:
        e.dispose()


def test_app_engine_has_pool_reset(postgres):
    from sqlalchemy import event

    from app.core.db import _reset_tenant, engine

    assert event.contains(engine, "reset", _reset_tenant)
