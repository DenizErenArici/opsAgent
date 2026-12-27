"""Şirket/üyelik fonksiyonlarının tek çağrı kapısı (Aşama 6a; SQL migration f1a2b3c4d5e6).

Fonksiyonlar sahip yetkisiyle çalışır; hata verince sabit bir kod fırlatır (P0001). Burada Türkçe mesaja
ve uygulama hatasına çevrilir. Çağrı bir savepoint içinde: hata isteğin transaction'ını bozmaz
(ardından denetim kaydı ya da başka yazma yapılabilir).
"""
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, ForbiddenError, ServiceUnavailableError

# Sadece bu adlar çağrılabilir: ad SQL'e metin olarak girer.
ALLOWED = {"create_tenant", "invite_lookup", "accept_invite", "team_members", "set_member_role", "remove_member",
           "clone_demo_tenant", "purge_demo_tenants", "purge_expired_rows"}
MESSAGES = {
    "invite_invalid": "Davet geçersiz ya da süresi dolmuş.",
    "last_owner": "Şirketin son sahibi çıkarılamaz ya da rolü düşürülemez. Önce başka birini sahip yapın.",
    "self": "Kendinizi çıkaramazsınız. Önce başka birini sahip yapın, o sizi çıkarabilir.",
    "not_member": "Kişi bu şirkette üye değil.",
    "bad_role": "Geçersiz rol.",
    "bad_kind": "Geçersiz şirket türü.",
    "forbidden": "Bu işlem için şirket sahibi olmalısınız.",
    "demo_full": "Şu an çok fazla demo açık, biraz sonra deneyin.",
    "no_template": "Demo hazır değil.",
    "signup_limit": "Bu hesapla açılabilecek şirket sınırına ulaşıldı.",
}
UNAVAILABLE = {"demo_full", "no_template"}


def call_rows(s: Session, fn: str, **params) -> list:
    if fn not in ALLOWED:
        raise ValueError(fn)
    args = ", ".join(f"{k} => :{k}" for k in params)
    try:
        with s.begin_nested():
            return list(s.execute(text(f"SELECT * FROM {fn}({args})"), params).all())
    except DBAPIError as e:
        code = getattr(e.orig, "sqlstate", None)
        msg = str(getattr(getattr(e.orig, "diag", None), "message_primary", "") or "")
        if code != "P0001" or msg not in MESSAGES:
            raise
        if msg == "forbidden":
            raise ForbiddenError(MESSAGES[msg]) from None
        if msg in UNAVAILABLE:
            raise ServiceUnavailableError(MESSAGES[msg]) from None
        raise ConflictError(MESSAGES[msg]) from None


def call(s: Session, fn: str, **params):
    """Tek satır döndüren fonksiyon: (tenant_id, user_id) gibi. Dönüşsüz (void) fonksiyonda None."""
    rows = call_rows(s, fn, **params)
    return tuple(rows[0]) if rows and len(rows[0]) > 1 else None
