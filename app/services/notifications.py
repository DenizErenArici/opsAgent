"""Zil (DECISIONS #84): kişiye bakması gereken şeyleri gösterir.

Ayrı bildirim tablosu yok: her şey zaten kayıtlı (öneriler, görevler, denetim kaydı, tarama); okurken toplanır.
Böylece bildirim kaybolmaz ya da eskimez: onaylanan öneri listeden kendiliğinden düşer. Saklanan tek şey kişinin en
son ne zaman baktığı (memberships.notifications_seen_at). Kim neyi görür: rol ya da görevi başlatan kişi.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.tenancy import current_tenant
from app.models.enums import ROLE_RANK, ActionStatus, MessageKind, Priority, Role, RunStatus, TicketStatus
from app.models.tables import AgentRun, AuditEvent, CrawlSource, Membership, PendingAction, Ticket, TicketMessage
from app.services import audit

WINDOW = timedelta(days=7)
LIMIT = 20  # toplam; okunmamış sayısı da en çok bu
CLOSED = (TicketStatus.RESOLVED, TicketStatus.WITHDRAWN)


def _item(kind: str, key, at: datetime, title: str | None = None, *, tool: str | None = None,
          ticket_id: int | None = None, run_id=None) -> dict:
    return {"kind": kind, "id": f"{kind}:{key}", "at": at, "title": title, "tool": tool, "ticket_id": ticket_id,
            "run_id": run_id and str(run_id)}


def _approvals(s: Session, since: datetime) -> list[dict]:
    rows = s.execute(select(PendingAction, AgentRun.target_ticket_id)
                     .join(AgentRun, AgentRun.id == PendingAction.run_id)
                     .where(PendingAction.status.in_((ActionStatus.PENDING, ActionStatus.UNKNOWN)),
                            PendingAction.created_at >= since)
                     .order_by(PendingAction.created_at.desc()).limit(LIMIT)).all()
    out = []
    for a, target in rows:
        unknown = a.status == ActionStatus.UNKNOWN
        out.append(_item("UNKNOWN" if unknown else "APPROVAL", a.id, (a.sent_at if unknown else None) or a.created_at,
                         tool=a.tool_name, ticket_id=target, run_id=a.run_id))
    drafts = s.execute(select(TicketMessage.id, TicketMessage.created_at, Ticket.id, Ticket.subject)
                       .join(Ticket, Ticket.id == TicketMessage.ticket_id)
                       .where(TicketMessage.kind == MessageKind.DRAFT, TicketMessage.created_at >= since,
                              Ticket.status != TicketStatus.WITHDRAWN)
                       .order_by(TicketMessage.created_at.desc()).limit(LIMIT)).all()
    return out + [_item("DRAFT", mid, at, subject, ticket_id=tid) for mid, at, tid, subject in drafts]


def _high(s: Session, since: datetime, user_id: int | None) -> list[dict]:
    """Yüksek'e çıkan ve hâlâ açık + yüksek olan talepler. Kişinin kendi yaptığı değişiklik ona bildirilmez."""
    events = s.scalars(select(AuditEvent).where(
        AuditEvent.at >= since, AuditEvent.action == audit.TICKET_UPDATED,
        AuditEvent.after["priority"].astext == Priority.HIGH).order_by(AuditEvent.at.desc()).limit(LIMIT)).all()
    last: dict[int, AuditEvent] = {}
    for e in events:
        last.setdefault(int(e.target_id), e)
    still = dict(s.execute(select(Ticket.id, Ticket.subject).where(
        Ticket.id.in_(last), Ticket.priority == Priority.HIGH, Ticket.status.not_in(CLOSED))).all())
    return [_item("HIGH", tid, e.at, still[tid], ticket_id=tid) for tid, e in last.items()
            if tid in still and (user_id is None or e.actor_user_id != user_id)]


def _my_runs(s: Session, since: datetime, user_id: int) -> list[dict]:
    rows = s.scalars(select(AgentRun).where(
        AgentRun.started_by_user_id == user_id, AgentRun.created_at >= since,
        AgentRun.status.in_((RunStatus.DONE, RunStatus.FAILED)), AgentRun.finished_at.is_not(None))
        .order_by(AgentRun.created_at.desc()).limit(LIMIT))
    return [_item(f"RUN_{r.status}", r.id, r.finished_at, r.question[:200], run_id=r.id) for r in rows]


def _system(s: Session, since: datetime) -> list[dict]:
    off = s.scalars(select(AuditEvent).where(
        AuditEvent.at >= since, AuditEvent.action == audit.WEBHOOK_UPDATED, AuditEvent.actor_user_id.is_(None),
        AuditEvent.after["active"].astext == "false").order_by(AuditEvent.at.desc()).limit(LIMIT))
    out = [_item("WEBHOOK_OFF", e.id, e.at, e.after.get("url")) for e in off]
    src = s.scalar(select(CrawlSource).where(CrawlSource.last_status == "FAILED", CrawlSource.last_finished_at >= since))
    return out + ([_item("CRAWL_FAILED", src.id, src.last_finished_at, src.start_url)] if src else [])


def _me(p: Principal, s: Session) -> tuple:
    return Membership.user_id == p.user_id, Membership.tenant_id == current_tenant(s)


def feed(s: Session, p: Principal, now: datetime | None = None) -> dict:
    since, rank = (now or datetime.now(timezone.utc)) - WINDOW, ROLE_RANK[p.role]
    items = _high(s, since, p.user_id)
    if p.user_id is not None:
        items += _my_runs(s, since, p.user_id)
    if rank >= ROLE_RANK[Role.APPROVER]:
        items += _approvals(s, since)
    if rank >= ROLE_RANK[Role.OWNER]:
        items += _system(s, since)
    items = sorted(items, key=lambda i: i["at"], reverse=True)[:LIMIT]
    seen = s.scalar(select(Membership.notifications_seen_at).where(*_me(p, s))) if p.user_id is not None else None
    for i in items:
        i["unread"] = seen is None or i["at"] > seen
    return {"items": items, "unread": sum(i["unread"] for i in items)}


def mark_seen(s: Session, p: Principal, until: datetime) -> None:
    """until: ekranda görünen en yeni bildirimin anı. "Şimdi" yazılsaydı liste çekildikten sonra gelen de okunmuş sayılırdı."""
    until = min(until, datetime.now(timezone.utc))
    s.execute(update(Membership).where(*_me(p, s), Membership.notifications_seen_at.is_(None)
                                       | (Membership.notifications_seen_at < until))
              .values(notifications_seen_at=until))
