"""'Demoyu dene' (Aşama 6a): şablonun kopyası geçici bir şirket, ziyaretçi OWNER. E-posta yok.

Kopya ve sınır (aynı anda en çok DEMO_MAX_ACTIVE) clone_demo_tenant fonksiyonunda (Task 3 migration);
DEMO_TTL sonra worker'ın temizliği siler. demo.invalid: gerçek posta kutusu olamaz (RFC 6761), giriş
kodu hiçbir yere gitmez; oturum kapanınca demoya geri dönülmez.
"""
import secrets
from urllib.parse import urlsplit

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core import config
from app.core.egress import demo_allowed
from app.core.errors import InvalidInputError
from app.core.tenancy import set_tenant
from app.models.tables import Ticket
from app.services import audit, outbox, tenant_fns, widget


def start(s: Session) -> tuple[int, int]:
    """Yeni demo şirketi: (tenant_id, user_id). Dolu ya da şablon yoksa ServiceUnavailableError."""
    email = f"demo-{secrets.token_hex(8)}@{config.DEMO_EMAIL_DOMAIN}"
    tenant_id, user_id = tenant_fns.call(s, "clone_demo_tenant", p_email=email, p_max=config.DEMO_MAX_ACTIVE)
    set_tenant(s, tenant_id)
    # Şablondaki widget taleplerinin takip token özeti kopyaya geçmesin: aynı bağlantı her demoda o talebin
    # kopyasını açmasın (güvenlik taraması 28 Aralık). RLS: sadece bu demonun satırları.
    s.execute(update(Ticket).where(Ticket.access_hash.is_not(None)).values(access_hash=None))
    audit.set_actor(s, email, user_id)
    audit.record(s, "tenant.created", "tenant", tenant_id, after={"kind": "DEMO"})
    # Her demonun kendi açık widget'ı (anahtar tekil, şablondan kopyalanmaz): örnek müşteri sayfası /demo/site.
    u = urlsplit(config.BASE_URL)
    widget.update_config(s, enabled=True, allowed_origins=[f"{u.scheme}://{u.netloc}"])
    return tenant_id, user_id


def check_egress(s: Session, url: str) -> None:
    """Demoda MCP ve tarayıcı sadece örnek sunuculara gider: herkese açık demo, sunucumuzu başkasına
    istek atan bir araca çevirmesin. Diğer kiracılarda bir şey yapmaz (egress.check_url yine çalışır)."""
    if outbox.is_demo(s) and not demo_allowed(url):
        raise InvalidInputError("Demoda sadece örnek sunuculara bağlanılır: " + ", ".join(config.DEMO_EGRESS_ALLOW))
