"""Uç noktaların ortak bağımlılıkları."""
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.db import SessionLocal


def get_session() -> Iterator[Session]:
    """Bir istek = bir transaction. Başarıda commit, hatada rollback.

    Servisler commit etmez; "işi bitti mi" kararını isteğin sahibi (burası) verir.
    """
    with SessionLocal() as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise


# scope="function": commit, cevap istemciye gitmeden ÖNCE yapılır. Varsayılan ("request")
# cevaptan sonra yapar; commit başarısız olursa istemci yine de "başarılı" görmüş olurdu.
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
