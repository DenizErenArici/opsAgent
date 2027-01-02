"""Denetim kaydı (Aşama 1c, DECISIONS #43): kim, ne zaman, neyi, önce/sonra.

- Kayıt işlemle aynı transaction'da yazılır: işlem geri alınırsa kaydı da gider ("oldu" diyen yalnız
  kayıt kalmaz); commit çağıranın.
- "Kim" oturumda taşınır (kiracı gibi): istekte bind_principal, worker'da "OpsAgent", CLI'de "cli"
  kurar. Servis imzaları değişmez; kurulmamışsa "system".
- Uygulama rolü bu tabloda sadece ekler ve okur (migration d4e5f6a7b8c9).
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tables import AuditEvent

TICKET_UPDATED = "ticket.updated"
MESSAGE_ADDED = "message.added"
DRAFT_EDITED = "draft.edited"
DRAFT_APPROVED = "draft.approved"
ACTION_APPROVED = "action.approved"
ACTION_REJECTED = "action.rejected"
ACTION_EXTERNAL = "action.external"  # dış işlemin sonucu (Aşama 11)
ACTION_UNDONE = "action.undone"
RUN_CANCELLED = "run.cancelled"
DRAFT_DISCARDED = "draft.discarded"
MESSAGE_REMOVED = "message.removed"  # geri alınan iç not; metni "before"da kalır
TICKET_WITHDRAWN = "ticket.withdrawn"
ARTICLE_CREATED = "article.created"
ARTICLE_UPDATED = "article.updated"
ARTICLE_DELETED = "article.deleted"  # son hali "before"da kalır
CRAWL_UPDATED = "crawl.updated"
MEMBER_ADDED = "member.added"
MEMBER_REMOVED = "member.removed"
API_KEY_CREATED = "api_key.created"
API_KEY_REVOKED = "api_key.revoked"
CUSTOMER_PLAN_CHANGED = "customer.plan_changed"
WEBHOOK_CREATED = "webhook.created"
WEBHOOK_UPDATED = "webhook.updated"
WEBHOOK_DELETED = "webhook.deleted"
MCP_CREATED = "mcp.create"
MCP_UPDATED = "mcp.update"
MCP_DELETED = "mcp.delete"
MCP_ROTATED = "mcp.rotate"
MCP_TOOLS = "mcp.tools"
IMPORT_PLANS = "import.plans"
IMPORT_CUSTOMERS = "import.customers"
WIDGET_SUBMITTED = "widget.submitted"
WIDGET_UPDATED = "widget.updated"
MAIL_RECEIVED = "mail.received"
MAIL_RULE_CREATED = "mail_rule.created"
MAIL_RULE_UPDATED = "mail_rule.updated"
MAIL_RULE_DELETED = "mail_rule.deleted"

_KEY = "actor"


def set_actor(s: Session, display: str, user_id: int | None = None) -> None:
    s.info[_KEY] = (display[:100], user_id)


def record(s: Session, action: str, target_type: str, target_id: str | int,
           before: dict | None = None, after: dict | None = None, *, tenant_id: int | None = None) -> AuditEvent:
    """tenant_id sadece CLI için (sahip rolü, kiracısı komuttan); verilmezse oturumun kiracısı."""
    actor, user_id = s.info.get(_KEY, ("system", None))
    event = AuditEvent(actor=actor, actor_user_id=user_id, action=action, target_type=target_type,
                       target_id=str(target_id), before=before, after=after)
    if tenant_id is not None:
        event.tenant_id = tenant_id
    s.add(event)
    s.flush()
    return event


def history(s: Session, target_type: str, target_id: str | int) -> list[AuditEvent]:
    return list(s.scalars(select(AuditEvent).where(
        AuditEvent.target_type == target_type, AuditEvent.target_id == str(target_id))
        .order_by(AuditEvent.at, AuditEvent.id)))


def stamp(s: Session, target_type: str, target_id: str | int, action: str) -> dict | None:
    """Panelde "kim, ne zaman, neden": bu olayın son kaydı."""
    e = next((e for e in reversed(history(s, target_type, target_id)) if e.action == action), None)
    return e and {"by": e.actor, "at": e.at, "note": (e.after or {}).get("note")}
