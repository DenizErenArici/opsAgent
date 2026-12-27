"""Şifresiz giriş ve panel oturumu (spec §6.3, DECISIONS #41).

Akış: e-posta -> 6 haneli kod (e-postayla) -> kod elle girilir -> DB'de oturum, çerezde rastgele token.
- Kod DB'de değil, SECRET_KEY ile HMAC özeti olarak durur: DB okunsa bile kod çıkarılamaz.
- Kod hiçbir HTTP cevabına, URL'ye, log'a girmez (gönderici konsol ya da SMTP).
- Kayıtlı olmayan e-postaya kod gitmez ama çağıran farkı göremez (request_code hep None döner).
- Oturum token'ı da DB'de sha256 özeti; çerezi çalan yoksa DB'den çerez üretilemez.
- users/memberships'te RLS (DECISIONS #42): okumadan önce kimin adına okunduğu kurulur
  (girişte e-posta, oturumda kullanıcı id); uygulama rolü başka kullanıcının satırını görmez.
"""
import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import exists, func, select, text, update
from sqlalchemy.orm import Session

from app.core import config
from app.core.mailer import get_mailer
from app.models.tables import AuthSession, LoginCode, Membership, User

LAST_SEEN_STEP = timedelta(minutes=1)  # her istekte yazma olmasın
log = logging.getLogger(__name__)


_SET = text("SELECT set_config(:n, :v, true)")  # SET LOCAL: transaction bitince düşer


def _as_login(s: Session, email: str) -> None:
    s.execute(_SET, {"n": "app.login_email", "v": email})


def _as_user(s: Session, user_id: int) -> None:
    s.execute(_SET, {"n": "app.user_id", "v": str(user_id)})


def _now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_email(raw: str) -> str:
    return raw.strip().lower()


def _code_hash(email: str, code: str) -> str:
    if not config.SECRET_KEY:
        raise RuntimeError("SECRET_KEY yok: .env'e ekle (plan 1b Task 0).")
    return hmac.new(config.SECRET_KEY.encode(), f"{email}:{code}".encode(), hashlib.sha256).hexdigest()


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def active_user(s: Session, email: str) -> User | None:
    """Girebilecek kullanıcı: devre dışı değil ve en az bir şirkette üye."""
    _as_login(s, email)
    return s.scalar(select(User).where(
        func.lower(User.email) == email, User.disabled_at.is_(None),
        exists().where(Membership.user_id == User.id)))


def is_disabled(s: Session, email: str) -> bool:
    """Hesap var ve devre dışı mı (kayıt: devre dışı hesaba yeni şirket açılmaz)."""
    _as_login(s, email)
    return s.scalar(select(User.disabled_at).where(func.lower(User.email) == email)) is not None


def request_code(s: Session, email: str) -> tuple[str, str, str] | None:
    """Kodu üretip kaydeder, gönderilecek e-postayı (alıcı, konu, gövde) DÖNER; göndermez. Gönderim
    cevaptan ve commit'ten sonra (send_login_mail, arka plan): SMTP süresi ya da hatası kayıtlı adresi
    ele vermesin, sayaçları geri almasın. Kayıtlı değilse None; çağıran cevabı aynı verir."""
    email = normalize_email(email)
    if email.endswith("@" + config.DEMO_EMAIL_DOMAIN):
        return None  # demo hesapları tekrar giriş yapmaz (oturum demo/davetle açılır); cevap kayıtsızla aynı
    if active_user(s, email) is None:
        return None  # cevap aynı kalsın: kayıtlı olup olmadığı dışarıdan anlaşılmaz
    return issue_code(s, email, f"{config.BASE_URL}/login")


def issue_code(s: Session, email: str, where: str, purpose: str = "LOGIN") -> tuple[str, str, str]:
    """Kodu kaydeder (aynı amaçtaki önceki kodlar ölür: amaç başına tek geçerli kod), e-posta üçlüsünü döner.
    Hesap kontrolü çağıranda (giriş: kayıtlı kullanıcı; davet kabulü (INVITE): davetteki adres)."""
    s.execute(update(LoginCode).where(LoginCode.email == email, LoginCode.purpose == purpose,
                                      LoginCode.used_at.is_(None)).values(used_at=_now()))
    code = f"{secrets.randbelow(10**6):06d}"
    s.add(LoginCode(email=email, code_hash=_code_hash(email, code), purpose=purpose,
                    expires_at=_now() + config.CODE_TTL))
    s.flush()
    minutes = int(config.CODE_TTL.total_seconds() // 60)
    return (email, "OpsAgent giriş kodunuz",
            f"Giriş kodunuz: {code}\n\n{where} sayfasına yazın. "
            f"Kod {minutes} dakika geçerli ve tek kullanımlık.\n"
            "Bu girişi siz istemediyseniz bu e-postayı yok sayın.")


def send_login_mail(to: str, subject: str, body: str) -> None:
    """Arka plan görevi (cevap gittikten sonra). Hata yutulur ve gövdesiz loglanır: kod loga girmez,
    kullanıcı 'kod gelmedi' deyip yeniden ister."""
    try:
        get_mailer().send(to, subject, body)
    except Exception as e:  # noqa: BLE001
        log.warning("Giriş e-postası gönderilemedi: %s", type(e).__name__)


def verify_code(s: Session, email: str, code: str) -> User | None:
    email = normalize_email(email)
    if email.endswith("@" + config.DEMO_EMAIL_DOMAIN):
        return None  # demo hesabı girişle açılmaz (request_code ile aynı kural): davet kodu buraya taşınamasın
    return active_user(s, email) if check_code(s, email, code) else None


def check_code(s: Session, email: str, code: str, purpose: str = "LOGIN") -> bool:
    """Kod doğru mu (kullanır). Yanlışsa deneme sayılır; 5'te kod ölür."""
    row = s.scalar(select(LoginCode).where(
        LoginCode.email == email, LoginCode.purpose == purpose, LoginCode.used_at.is_(None),
        LoginCode.expires_at > _now(),
        LoginCode.attempts < config.CODE_MAX_ATTEMPTS)
        .order_by(LoginCode.created_at.desc(), LoginCode.id.desc()).limit(1)
        .with_for_update())  # aynı kodla iki eşzamanlı deneme sayacı atlamasın
    if row is None:
        return False
    if not hmac.compare_digest(row.code_hash, _code_hash(email, code.strip())):
        row.attempts += 1  # 5'e ulaşınca sorgu bu kodu bir daha bulmaz
        return False
    row.used_at = _now()
    return True


def user_by_id(s: Session, user_id: int) -> User | None:
    _as_user(s, user_id)  # users RLS: kendi satırı
    return s.get(User, user_id)


def memberships_of(s: Session, user_id: int) -> list[Membership]:
    _as_user(s, user_id)
    return list(s.scalars(select(Membership).where(Membership.user_id == user_id)
                          .order_by(Membership.tenant_id)))


def create_session(s: Session, user: User, ip: str | None, user_agent: str | None,
                   tenant_id: int | None = None) -> tuple[str, AuthSession]:
    """Ham token sadece döner (çereze yazılır); DB'de özeti. tenant_id: oturum o şirkette başlar
    (kayıt/davet/demo; çağıran üyeliği yeni açtı). Yoksa tek üyelikte o şirket, çoklu üyelikte seçim."""
    token = secrets.token_urlsafe(32)  # 256 bit
    if tenant_id is None:
        members = memberships_of(s, user.id)
        tenant_id = members[0].tenant_id if len(members) == 1 else None
    session = AuthSession(
        token_hash=sha256_hex(token), user_id=user.id, tenant_id=tenant_id,
        csrf_token=secrets.token_urlsafe(32), expires_at=_now() + config.SESSION_ABSOLUTE,
        ip=ip, user_agent=(user_agent or "")[:200] or None)
    s.add(session)
    s.flush()
    return token, session


def load_session(s: Session, token: str | None) -> AuthSession | None:
    if not token:
        return None
    session = s.scalar(select(AuthSession).where(AuthSession.token_hash == sha256_hex(token)))
    now = _now()
    if (session is None or session.revoked_at is not None or session.expires_at <= now
            or session.last_seen_at + config.SESSION_IDLE <= now):
        return None
    _as_user(s, session.user_id)  # bundan sonra bu kullanıcının users/memberships satırları görünür
    if s.scalar(select(User.disabled_at).where(User.id == session.user_id)) is not None:
        return None
    if session.last_seen_at + LAST_SEEN_STEP <= now:
        session.last_seen_at = now
    return session


def revoke(s: Session, session: AuthSession) -> None:
    session.revoked_at = _now()
