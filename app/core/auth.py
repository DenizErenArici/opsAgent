"""İsteğin kimliği (spec §6.3, plan 1b Task 4): kim, hangi şirket, hangi rol.

- /api/...: `Authorization: Bearer oa_<önek>_<gizli>` varsa anahtar (entegrasyonlar). Yoksa oturum
  çerezi (React panel, Aşama 3, DECISIONS #46): çerezli yazma isteği X-CSRF-Token başlığı ister,
  başlık oturumun csrf_token'ına eşit olmalı. Başka site tarayıcıya çerezi gönderttirebilir ama
  başlığın değerini bilemez (CORS yok: /api/v1/me cevabını okuyamaz). Anahtar varken çerez bakılmaz.
- Panel sadece oturum çerezi kabul eder; üyelik ve rol HER istekte yeniden okunur: rol değişikliği
  ya da şirketten çıkarma oturum süresini beklemeden etkili olur.
"""
import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AuthRequired, ForbiddenError, TenantRequired
from app.core.netsec import same_token
from app.core.tenancy import set_tenant
from app.models.enums import Role
from app.models.tables import ApiKey, Membership, Tenant, User
from app.services import audit
from app.services.auth import load_session, sha256_hex

SESSION_COOKIE = "__Host-opsagent_session"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
LAST_USED_STEP = timedelta(minutes=1)


@dataclass(frozen=True)
class Principal:
    tenant_id: int
    role: Role
    user_id: int | None
    api_key_id: int | None
    display: str  # karar kaydında görünen ad: e-posta ya da "api:<anahtar adı>"
    csrf_token: str | None  # sadece panel oturumunda
    tenant_name: str = ""  # panel üst çubuğu
    tenant_kind: str = "SEED"  # DEMO: e-posta/webhook Giden kutusuna, MCP/tarayıcı izin listesine (outbox, demo.check_egress); SIGNUP: eval yok


def _from_api_key(s: Session, header: str | None) -> Principal:
    scheme, _, token = (header or "").partition(" ")
    parts = token.strip().split("_", 2)
    if scheme.lower() != "bearer" or len(parts) != 3 or parts[0] != "oa" or not parts[2]:
        raise AuthRequired("Geçerli bir API anahtarı gerekli (Authorization: Bearer oa_...).")
    key = s.scalar(select(ApiKey).where(ApiKey.prefix == parts[1], ApiKey.revoked_at.is_(None)))
    if key is None or not hmac.compare_digest(key.key_hash, sha256_hex(parts[2])):
        raise AuthRequired("Geçerli bir API anahtarı gerekli (Authorization: Bearer oa_...).")
    now = datetime.now(timezone.utc)
    if key.last_used_at is None or key.last_used_at + LAST_USED_STEP <= now:
        key.last_used_at = now
    kind = s.scalar(select(Tenant.kind).where(Tenant.id == key.tenant_id))
    return Principal(key.tenant_id, key.role, None, key.id, f"api:{key.name}", None, tenant_kind=kind)


def _from_cookie(s: Session, token: str | None) -> Principal:
    session = load_session(s, token)
    if session is None:
        raise AuthRequired("Oturum yok ya da süresi doldu.")
    if session.tenant_id is None:
        raise TenantRequired("Şirket seçin.")
    row = s.execute(select(Membership.role, User.email, Tenant.name, Tenant.kind)
                    .join(User, User.id == Membership.user_id).join(Tenant, Tenant.id == Membership.tenant_id)
                    .where(Membership.user_id == session.user_id,
                           Membership.tenant_id == session.tenant_id)).first()
    if row is None:  # şirketten çıkarılmış: başka şirketi varsa seçime, yoksa girişe
        if s.scalar(select(Membership.tenant_id).where(Membership.user_id == session.user_id).limit(1)) is not None:
            raise TenantRequired("Bu şirkette üyeliğiniz yok; şirket seçin.")
        raise AuthRequired("Bu şirkette üyeliğiniz yok.")
    return Principal(session.tenant_id, row.role, session.user_id, None, row.email, session.csrf_token, row.name,
                     row.kind)


def bind_principal(s: Session, request: Request) -> Principal:
    """Kimliği çözer, oturumun kiracısını kurar (RLS), request.state.principal'a yazar."""
    if request.url.path.startswith("/api/") and request.headers.get("authorization"):
        p = _from_api_key(s, request.headers.get("authorization"))
    elif request.url.path.startswith("/api/"):
        p = _from_cookie(s, request.cookies.get(SESSION_COOKIE))
        if request.method not in SAFE_METHODS and not same_token(p.csrf_token, request.headers.get("x-csrf-token")):
            raise ForbiddenError("CSRF başlığı eksik ya da geçersiz (X-CSRF-Token).")
    else:
        p = _from_cookie(s, request.cookies.get(SESSION_COOKIE))
    set_tenant(s, p.tenant_id)
    audit.set_actor(s, p.display, p.user_id)  # denetim kaydının "kim"i
    request.state.principal = p
    return p
