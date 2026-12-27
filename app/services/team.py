"""Ekip: üyeler, roller, davetler (Aşama 6a). Sadece şirket sahibi (API'de require(OWNER)).

Üyelik okuma/yazma SECURITY DEFINER fonksiyonlarında (team_members, set_member_role, remove_member):
uygulama rolü memberships'e yazamaz; çağıranın sahip olduğu ve son sahibin korunması fonksiyonun içinde.
Davet satırı RLS'li (invites): kendi şirketinin davetlerini görür. Bağlantıdaki token DB'de sha256 özeti.
"""
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import config
from app.core.errors import ConflictError, InvalidInputError, NotFoundError
from app.core.tenancy import current_tenant
from app.models.enums import Role
from app.models.tables import Invite
from app.services import audit, auth, outbox, tenant_fns


def members(s: Session) -> list[dict]:
    return [r._asdict() for r in tenant_fns.call_rows(s, "team_members")]


def pending(s: Session) -> list[Invite]:
    return list(s.scalars(select(Invite).where(
        Invite.accepted_at.is_(None), Invite.revoked_at.is_(None), Invite.expires_at > auth._now())
        .order_by(Invite.created_at.desc())))


def invite(s: Session, email: str, role: Role, by: str) -> tuple[Invite, str]:
    """Davet açar, ham token'ı döner (sadece bağlantıda). Aynı adrese bekleyen davet iptal edilir."""
    email = auth.normalize_email(email)
    if outbox.is_demo(s):
        if not email.endswith("@" + config.DEMO_EMAIL_DOMAIN):
            # Demo gerçek bir kişinin adresiyle hesap açamasın (e-posta zaten gitmez, giden kutusuna düşer).
            raise InvalidInputError(f"Demoda davet sadece @{config.DEMO_EMAIL_DOMAIN} adreslerine gider.")
        # Adres kiracıya özel (ayse -> ayse.<kiracı>): kullanıcılar şirketler arası ortak, aynı adı davet eden
        # başka bir demo kodu kendi kutusunda okuyup o hesapla bu demoya geçemesin (güvenlik incelemesi 27 Aralık).
        local, tid = email.rsplit("@", 1)[0], current_tenant(s)
        if not local.endswith(f".{tid}"):
            email = f"{local}.{tid}@{config.DEMO_EMAIL_DOMAIN}"
    if any(m["email"] == email for m in members(s)):
        raise ConflictError("Bu kişi zaten şirkette üye.")
    now = auth._now()
    for old in pending(s):
        if old.email == email:
            old.revoked_at = now
    token = secrets.token_urlsafe(32)
    inv = Invite(email=email, role=role, token_hash=auth.sha256_hex(token), invited_by=by,
                 expires_at=now + config.INVITE_TTL)
    s.add(inv)
    s.flush()
    audit.record(s, "invite.created", "invite", inv.id, after={"email": email, "role": str(role)})
    return inv, token


def invite_mail(inv: Invite, token: str, tenant_name: str) -> tuple[str, str, str]:
    days = config.INVITE_TTL.days
    return (inv.email, f"{tenant_name} sizi OpsAgent'e davet etti",
            f"{inv.invited_by}, sizi {tenant_name} şirketine davet etti.\n\n"
            f"Daveti kabul etmek için: {config.BASE_URL}/invite/{token}\n"
            f"Bağlantı {days} gün geçerli ve tek kullanımlık. Açınca bu adrese bir kod göndereceğiz.\n"
            "Bu daveti beklemiyorsanız e-postayı yok sayın.")


def revoke(s: Session, invite_id: int) -> None:
    inv = s.get(Invite, invite_id)
    if inv is None or inv.accepted_at is not None or inv.revoked_at is not None:
        raise NotFoundError("Davet bulunamadı.")
    inv.revoked_at = auth._now()
    audit.record(s, "invite.revoked", "invite", inv.id, before={"email": inv.email, "role": str(inv.role)})


def set_role(s: Session, user_id: int, role: Role) -> None:
    before = next((m["role"] for m in members(s) if m["user_id"] == user_id), None)
    tenant_fns.call(s, "set_member_role", p_user_id=user_id, p_role=str(role))
    audit.record(s, "member.role_changed", "user", user_id, before={"role": before}, after={"role": str(role)})


def remove(s: Session, user_id: int) -> None:
    before = next((m for m in members(s) if m["user_id"] == user_id), None)
    tenant_fns.call(s, "remove_member", p_user_id=user_id)
    audit.record(s, "member.removed", "user", user_id,
                 before={"email": before["email"], "role": before["role"]} if before else None)
