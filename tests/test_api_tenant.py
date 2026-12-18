"""İstek oturumu kiracıyı nereden alır (1a: DEFAULT_TENANT; 1b: giriş yapan kullanıcı)."""
import pytest
from sqlalchemy import select, text

from app.api import deps
from app.core import config
from app.models.tables import Ticket


@pytest.fixture
def default_tenant(monkeypatch):
    def use(slug):
        monkeypatch.setattr(config, "DEFAULT_TENANT", slug)
        deps.get_tenant_id.cache_clear()
    yield use
    deps.get_tenant_id.cache_clear()  # sonraki testler gerçek ayarı çözsün


def test_request_session_gets_default_tenant(postgres, default_tenant):
    # client fixture get_session'ı değiştirir; bu yüzden gerçek dependency doğrudan çağrılır
    # (geliştirme DB'sindeki seed verisi, yalnız okuma).
    default_tenant("rezervix")
    gen = deps.get_session(deps.get_tenant_id())
    s = next(gen)
    try:
        assert s.scalar(text("SELECT current_setting('app.tenant_id', true)")) == "2"
        ids = s.scalars(select(Ticket.id)).all()
        if not ids:
            pytest.skip("geliştirme DB'sinde Rezervix verisi yok: python -m seed")
        assert all(i >= 1_000_000 for i in ids)  # sadece Rezervix
    finally:
        gen.close()


def test_unknown_default_tenant_fails_loudly(postgres, default_tenant):
    from app.core.errors import NotFoundError

    default_tenant("boyle-bir-kiraci-yok")
    with pytest.raises(NotFoundError):
        deps.get_tenant_id()
