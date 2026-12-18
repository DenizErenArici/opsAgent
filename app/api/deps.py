"""Uç noktaların ortak bağımlılıkları."""
from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core import config
from app.core.db import SessionLocal
from app.core.tenancy import set_tenant, tenant_id_by_slug


@lru_cache
def get_tenant_id() -> int:
    """İsteğin kiracısı. 1a: .env DEFAULT_TENANT (slug), süreç başına bir kez çözülür; yanlış
    slug ilk istekte NotFoundError verir. 1b'de giriş yapan kullanıcının kiracısı olur: tek
    değişiklik noktası burası."""
    with SessionLocal() as s:
        return tenant_id_by_slug(s, config.DEFAULT_TENANT)


def get_session(tenant_id: Annotated[int, Depends(get_tenant_id)]) -> Iterator[Session]:
    """Bir istek = bir transaction. Başarıda commit, hatada rollback.

    Servisler commit etmez; "işi bitti mi" kararını isteğin sahibi (burası) verir.
    Kiracı transaction başında kurulur: RLS ve ORM filtresi her sorguda onu kullanır.
    """
    with SessionLocal() as session:
        set_tenant(session, tenant_id)
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise


# scope="function": commit, cevap istemciye gitmeden ÖNCE yapılır. Varsayılan ("request")
# cevaptan sonra yapar; commit başarısız olursa istemci yine de "başarılı" görmüş olurdu.
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
