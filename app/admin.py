"""Yönetim komutu: kullanıcı ve API anahtarı. Tablo sahibi rolüyle çalışır (uygulama rolü
kullanıcı/üyelik/anahtar yazamaz: en az yetki, migration b2c3d4e5f6a7).

    python -m app.admin user add --email E --name N --tenant defterix --role AGENT
    python -m app.admin user remove --email E --tenant defterix
    python -m app.admin api-key create --tenant defterix --name ci --role VIEWER
    python -m app.admin api-key list --tenant defterix
    python -m app.admin api-key revoke --prefix 1a2b3c4d
"""
import argparse
import secrets
import sys
from datetime import datetime, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError
from app.core.tenancy import tenant_id_by_slug
from app.models.enums import Role
from app.models.tables import ApiKey, AuthSession, Membership, User
from app.services import audit
from app.services.auth import normalize_email, sha256_hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


def add_user(s: Session, email: str, name: str, slug: str, role: Role) -> None:
    """Kullanıcı yoksa oluşturur; üyeliği ekler ya da rolünü günceller."""
    tenant_id, email = tenant_id_by_slug(s, slug), normalize_email(email)
    user = s.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, name=name)
        s.add(user)
        s.flush()
    else:
        user.name = name
    member = s.scalar(select(Membership).where(Membership.user_id == user.id, Membership.tenant_id == tenant_id))
    before = None if member is None else {"role": str(member.role)}
    if member is None:
        s.add(Membership(user_id=user.id, tenant_id=tenant_id, role=role))
    else:
        member.role = role
    s.flush()
    audit.record(s, audit.MEMBER_ADDED, "user", email, before, {"role": str(role)}, tenant_id=tenant_id)


def remove_user(s: Session, email: str, slug: str) -> None:
    """Üyeliği siler ve o şirketteki açık oturumları iptal eder (panel zaten her istekte üyeliğe bakar;
    iptal ikinci emniyet ve kayıtta 'ne zaman atıldı' izi)."""
    tenant_id = tenant_id_by_slug(s, slug)
    user_id = s.scalar(select(User.id).where(User.email == normalize_email(email)))
    if user_id is None:
        raise NotFoundError(f"Kullanıcı '{email}' bulunamadı")
    role = s.scalar(select(Membership.role).where(Membership.user_id == user_id, Membership.tenant_id == tenant_id))
    if role is None:
        raise NotFoundError(f"'{email}' kullanıcısının '{slug}' şirketinde üyeliği yok")
    s.execute(delete(Membership).where(Membership.user_id == user_id, Membership.tenant_id == tenant_id))
    audit.record(s, audit.MEMBER_REMOVED, "user", normalize_email(email),
                 {"role": str(role)}, tenant_id=tenant_id)
    s.execute(update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None),
                                        (AuthSession.tenant_id == tenant_id) | AuthSession.tenant_id.is_(None))
              .values(revoked_at=_now()))


def create_api_key(s: Session, slug: str, name: str, role: Role) -> str:
    """Anahtarı döner (bir kez gösterilir); DB'de önek + sha256(gizli). Kaybolursa yenisi üretilir."""
    prefix, secret = secrets.token_hex(4), secrets.token_urlsafe(32)
    tenant_id = tenant_id_by_slug(s, slug)
    s.add(ApiKey(tenant_id=tenant_id, name=name, prefix=prefix, key_hash=sha256_hex(secret), role=role))
    s.flush()
    audit.record(s, audit.API_KEY_CREATED, "api_key", prefix, after={"name": name, "role": str(role)},
                 tenant_id=tenant_id)
    return f"oa_{prefix}_{secret}"


def list_api_keys(s: Session, slug: str) -> list[ApiKey]:
    return list(s.scalars(select(ApiKey).where(ApiKey.tenant_id == tenant_id_by_slug(s, slug))
                          .order_by(ApiKey.created_at)))


def revoke_api_key(s: Session, prefix: str) -> None:
    tenant_id = s.scalar(update(ApiKey).where(ApiKey.prefix == prefix, ApiKey.revoked_at.is_(None))
                         .values(revoked_at=_now()).returning(ApiKey.tenant_id))
    if tenant_id is None:
        raise NotFoundError(f"Etkin anahtar '{prefix}' bulunamadı")
    audit.record(s, audit.API_KEY_REVOKED, "api_key", prefix, tenant_id=tenant_id)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.admin")
    sub = p.add_subparsers(dest="cmd", required=True)
    roles = [r.value for r in Role]
    user = sub.add_parser("user").add_subparsers(dest="action", required=True)
    add = user.add_parser("add")
    for flag in ("--email", "--name", "--tenant"):
        add.add_argument(flag, required=True)
    add.add_argument("--role", required=True, choices=roles)
    rm = user.add_parser("remove")
    rm.add_argument("--email", required=True)
    rm.add_argument("--tenant", required=True)
    key = sub.add_parser("api-key").add_subparsers(dest="action", required=True)
    create = key.add_parser("create")
    create.add_argument("--tenant", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--role", required=True, choices=roles)
    key.add_parser("list").add_argument("--tenant", required=True)
    key.add_parser("revoke").add_argument("--prefix", required=True)
    return p


def _run(s: Session, a: argparse.Namespace) -> None:
    audit.set_actor(s, "cli")
    match a.cmd, a.action:
        case "user", "add":
            add_user(s, a.email, a.name, a.tenant, Role(a.role))
            print(f"{normalize_email(a.email)} → {a.tenant} ({a.role})")
        case "user", "remove":
            remove_user(s, a.email, a.tenant)
            print(f"{normalize_email(a.email)} {a.tenant} şirketinden çıkarıldı, oturumları iptal edildi")
        case "api-key", "create":
            key = create_api_key(s, a.tenant, a.name, Role(a.role))
            print("Anahtar (bir daha gösterilmez, şimdi kaydedin):")
            print(key)
        case "api-key", "list":
            for k in list_api_keys(s, a.tenant):
                state = "iptal" if k.revoked_at else "etkin"
                print(f"{k.prefix}  {k.name}  {k.role}  {state}  son kullanım: {k.last_used_at or '-'}")
        case "api-key", "revoke":
            revoke_api_key(s, a.prefix)
            print(f"{a.prefix} iptal edildi")


def main(argv: list[str] | None = None, s: Session | None = None) -> int:
    """s verilirse (testler) o oturumda çalışır ve commit etmez; yoksa sahip rolüyle açar, commit eder."""
    a = _parser().parse_args(argv)
    try:
        if s is not None:
            _run(s, a)
        else:
            from app.core.db import require_owner_engine
            with Session(require_owner_engine()) as owner, owner.begin():
                _run(owner, a)
    except AppError as e:
        print(f"hata: {e.message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
