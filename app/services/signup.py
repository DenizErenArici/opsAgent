"""Kendi kendine kayıt (Aşama 6a): e-posta kodu doğrulanınca yeni şirket açılır, kişi OWNER olur.

Giriş koduyla aynı desen (app/services/auth.py): kod HMAC özeti, tek geçerli kod, 5 yanlışta ölür.
Fark: kayıtlı adrese de kod gider (kayıt yeni şirket açar; mevcut hesaba yeni üyelik eklenir), yani
cevap ve gönderim her adres için aynı: hesabın varlığı dışarıdan anlaşılmaz.
Şirket ve üyelik yazması create_tenant fonksiyonunda (uygulama rolü bu tablolara yazamaz).
"""
import hmac
import secrets

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import config
from app.core.tenancy import set_tenant
from app.models.tables import SignupCode
from app.services import audit, auth, tenant_fns


def request(s: Session, email: str, company_name: str, description: str) -> tuple[str, str, str]:
    """Kodu kaydeder, gönderilecek e-postayı (alıcı, konu, gövde) döner; göndermez (bkz. auth.request_code)."""
    email = auth.normalize_email(email)
    now = auth._now()
    s.execute(update(SignupCode).where(SignupCode.email == email, SignupCode.used_at.is_(None))
              .values(used_at=now))  # önceki kodlar ölür
    code = f"{secrets.randbelow(10**6):06d}"
    s.add(SignupCode(email=email, code_hash=auth._code_hash(email, code), company_name=company_name,
                     description=description, expires_at=now + config.CODE_TTL))
    s.flush()
    minutes = int(config.CODE_TTL.total_seconds() // 60)
    return (email, "OpsAgent kayıt kodunuz",
            f"Kayıt kodunuz: {code}\n\n{config.BASE_URL}/signup sayfasına yazın. "
            f"Kod {minutes} dakika geçerli ve tek kullanımlık.\n"
            "Bu kaydı siz istemediyseniz bu e-postayı yok sayın; kod girilmeden şirket açılmaz.")


def verify(s: Session, email: str, code: str) -> tuple[int, int] | None:
    """Kod doğruysa şirketi açar: (tenant_id, user_id). Yanlış, süresi dolmuş ya da devre dışı hesapsa None."""
    email = auth.normalize_email(email)
    row = s.scalar(select(SignupCode).where(
        SignupCode.email == email, SignupCode.used_at.is_(None), SignupCode.expires_at > auth._now(),
        SignupCode.attempts < config.CODE_MAX_ATTEMPTS)
        .order_by(SignupCode.created_at.desc(), SignupCode.id.desc()).limit(1).with_for_update())
    if row is None:
        return None
    if not hmac.compare_digest(row.code_hash, auth._code_hash(email, code.strip())):
        row.attempts += 1
        return None
    row.used_at = auth._now()
    if auth.is_disabled(s, email):
        return None
    tenant_id, user_id = tenant_fns.call(s, "create_tenant", p_email=email, p_name=row.company_name,
                                         p_description=row.description, p_kind="SIGNUP")
    set_tenant(s, tenant_id)  # denetim kaydı yeni şirketin
    audit.set_actor(s, email, user_id)
    audit.record(s, "tenant.created", "tenant", tenant_id, after={"name": row.company_name, "kind": "SIGNUP"})
    return tenant_id, user_id
