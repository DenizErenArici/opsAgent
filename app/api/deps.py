"""Uç noktaların ortak bağımlılıkları."""
from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.auth import Principal, bind_principal
from app.core.db import SessionLocal
from app.core.errors import ForbiddenError
from app.core.netsec import same_token
from app.models.enums import ROLE_RANK, Role


def get_session(request: Request) -> Iterator[Session]:
    """Bir istek = bir transaction. Başarıda commit, hatada rollback.

    Servisler commit etmez; "işi bitti mi" kararını isteğin sahibi (burası) verir.
    Kimlik ve kiracı transaction başında çözülür (bind_principal): RLS ve ORM filtresi her sorguda
    o kiracıyı kullanır. Kimlik yoksa istek servise hiç ulaşmaz.
    """
    with SessionLocal() as session:
        try:
            bind_principal(session, request)
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise


def get_public_session() -> Iterator[Session]:
    """Kimliksiz, kiracısız oturum: sadece giriş yolları (platform tabloları, RLS yok).
    Kiracı tablolarına bu oturumla dokunulmaz: app.tenant_id boş, RLS hiçbir satır göstermez."""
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
PublicSessionDep = Annotated[Session, Depends(get_public_session, scope="function")]


def require(min_role: Role) -> Callable:
    """Rol kapısı. Roller hiyerarşik: üst rol alttakinin her yetkisine sahip. SessionDep'e bağlı:
    kimlik önce çözülür, aynı istek oturumu kullanılır. Okuma (VIEWER) için gerekmez: girişli herkes."""
    def check(request: Request, s: SessionDep) -> Principal:
        p: Principal = request.state.principal
        if ROLE_RANK[p.role] < ROLE_RANK[min_role]:
            raise ForbiddenError("Bu işlem için yetkiniz yok.")
        return p
    return check


def forbid_signup(request: Request) -> None:
    """Eval raporları ürünün kendi ölçümü (Defterix verisiyle koşulur, eval/reports, kiracıya bağlı değil):
    sadece bizim örnek şirketlerimiz (SEED) ve demo görür; kayıtla gelen şirket başkasının verisini görmesin."""
    if request.state.principal.tenant_kind == "SIGNUP":
        raise ForbiddenError("Bu şirkette ölçüm koşulmadı.")


async def check_csrf(request: Request, s: SessionDep) -> None:
    """Panelde durum değiştiren istek: form alanı csrf_token ya da başlık X-CSRF-Token (HTMX),
    oturumun token'ına eşit olmalı. Başka site formu gönderebilir ama bu değeri okuyamaz.
    Panel router'ının dependency'si; SessionDep'e bağlı: önce kimlik çözülür (principal hazır). API'de
    aynı kontrol bind_principal'da (çerezli API isteği, sadece başlık; anahtarlı istekte gerekmez)."""
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return
    got = request.headers.get("x-csrf-token") or (await request.form()).get("csrf_token")
    if not same_token(request.state.principal.csrf_token, got):
        raise ForbiddenError("Form süresi dolmuş. Sayfayı yenileyip tekrar deneyin.")
