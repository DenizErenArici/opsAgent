"""Kiracı bağlamı: kim olduğunu bilmeyen bir oturum hiçbir kiracının verisini görmez.

İki katman (DECISIONS #40):
1. ORM filtresi: her SELECT/UPDATE/DELETE'e `tenant_id = <oturumun kiracısı>` eklenir
   (with_loader_criteria). Repository'ler tek tek filtre yazmaz; unutulamaz.
2. Postgres RLS: aynı kural veritabanında. Ham SQL ya da ORM'i atlayan bir sorgu da başka kiracının
   satırını göremez; yazarken de WITH CHECK başka kiracıya kayıt açtırmaz.

Kiracı her transaction başında `set_config('app.tenant_id', ..., true)` ile kurulur. `true` = SET LOCAL:
ayar transaction bitince düşer; havuzdan aynı bağlantıyı alan sonraki iş eski kiracıyı taşımaz.
Oturum kiracıyı `info`'da tutar, commit sonrası yeni transaction'da `after_begin` yeniden kurar.

Kiracı yoksa: ORM filtresi eklenmez (sahip rolüyle çalışan seed/migration için), uygulama rolünde RLS
sıfır satır döndürür (fail-closed), ekleme NOT NULL hatası verir (tenant_id varsayılanı bu ayardan).
"""
from sqlalchemy import event, select, text
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from app.core.config import TENANT_SETTING
from app.core.errors import NotFoundError
from app.models.tables import Tenant, TenantScoped

_KEY = "tenant_id"
_SET = text("SELECT set_config(:name, :value, true)")


def set_tenant(s: Session, tenant_id: int) -> None:
    """Oturumun kiracısını kurar: açık transaction'da hemen, sonrakilerde after_begin ile."""
    s.info[_KEY] = int(tenant_id)
    s.execute(_SET, {"name": TENANT_SETTING, "value": str(int(tenant_id))})


def current_tenant(s: Session) -> int | None:
    return s.info.get(_KEY)


def tenant_id_by_slug(s: Session, slug: str) -> int:
    """tenants platform tablosu (RLS yok, uygulama rolü okur)."""
    tenant_id = s.scalar(select(Tenant.id).where(Tenant.slug == slug))
    if tenant_id is None:
        raise NotFoundError(f"Kiracı '{slug}' bulunamadı")
    return tenant_id


@event.listens_for(Session, "after_begin")
def _set_on_begin(session: Session, transaction, connection) -> None:
    tenant_id = session.info.get(_KEY)
    if tenant_id is not None:
        connection.execute(_SET, {"name": TENANT_SETTING, "value": str(tenant_id)})


@event.listens_for(Session, "do_orm_execute")
def _filter_by_tenant(state: ORMExecuteState) -> None:
    tenant_id = state.session.info.get(_KEY)
    if tenant_id is None or not (state.is_select or state.is_update or state.is_delete):
        return
    state.statement = state.statement.options(with_loader_criteria(
        TenantScoped, lambda cls: cls.tenant_id == tenant_id, include_aliases=True))
