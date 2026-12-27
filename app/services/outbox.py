"""Demo giden kutusu: demo kiracısının e-postaları (ve webhook çağrıları, webhooks.deliver) dışarı gitmez,
demo_outbox'a yazılır. Diğer kiracılarda gönderim bugünkü gibi. Tek giriş noktası: send_mail."""
from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.mailer import get_mailer
from app.core.tenancy import current_tenant
from app.models.enums import OutboxKind, TenantKind
from app.models.tables import DemoOutbox, Tenant


def is_demo(s: Session) -> bool:
    tid = current_tenant(s)
    return tid is not None and s.scalar(select(Tenant.kind).where(Tenant.id == tid)) == TenantKind.DEMO


def record(s: Session, kind: str, to: str, subject: str, body: str) -> DemoOutbox:
    row = DemoOutbox(kind=OutboxKind(kind), recipient=to[:500], subject=subject[:200], body=body)
    s.add(row)
    s.flush()
    return row


def send_mail(s: Session, to: str, subject: str, body: str, *, later: BackgroundTasks | None = None) -> None:
    """Demo: kutuya satır (aynı transaction). Değilse later varsa cevaptan sonra (auth.send_login_mail:
    SMTP hatası cevabı bozmasın), yoksa hemen."""
    if is_demo(s):
        record(s, "MAIL", to, subject, body)
    elif later is not None:
        from app.services.auth import send_login_mail  # auth -> outbox döngüsü olmasın
        later.add_task(send_login_mail, to, subject, body)
    else:
        get_mailer().send(to, subject, body)
