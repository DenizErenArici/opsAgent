"""Genel bakış (Aşama 3): panelin ana ekranı. İnsanın neyi beklediği (onay kuyruğu, onay süresi)
ve ajanın ne yaptığı (son 14 gün, sonuca göre). Her sorgu kiracı filtreli (ORM + RLS)."""
from datetime import timedelta

from sqlalchemy import Date, cast, func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.enums import ActionStatus, MessageKind, RunStatus, TicketStatus
from app.models.enums import StepType
from app.models.tables import AgentRun, AgentStep, PendingAction, Ticket, TicketMessage
from app.services import actions

TZ = "Europe/Istanbul"  # gün sınırı kullanıcının gününe göre (UTC'de gece 21:00'de gün değişirdi)
DAYS = 14
QUEUE_LIMIT = 20
_BUCKET = {RunStatus.DONE: "done", RunStatus.WAITING_APPROVAL: "waiting",
           RunStatus.FAILED: "failed", RunStatus.RUNNING: "running"}


def _count(s: Session, model, *where) -> int:
    return s.scalar(select(func.count()).select_from(model).where(*where))


def _runs_by_day(s: Session, today) -> list[dict]:
    day = cast(func.timezone(TZ, AgentRun.created_at), Date)
    start = today - timedelta(days=DAYS - 1)
    rows = s.execute(select(day, AgentRun.status, func.count()).where(day >= start)
                     .group_by(day, AgentRun.status)).all()
    days = {start + timedelta(days=i): dict.fromkeys(_BUCKET.values(), 0) for i in range(DAYS)}
    for d, status, n in rows:
        if d in days:
            days[d][_BUCKET[RunStatus(status)]] += n
    return [{"day": d, **v} for d, v in days.items()]


def _queue(s: Session) -> list[dict]:
    """Onay bekleyen her şey, en eski önce (bekleme uzadıkça yukarı çıkar)."""
    items = []
    pending = s.scalars(select(PendingAction).where(PendingAction.status == ActionStatus.PENDING)
                        .order_by(PendingAction.created_at).limit(QUEUE_LIMIT))
    for a in pending:
        try:
            d = actions.describe(s, a)
            title, detail = d["target"], f"{d['field']}: {d['old']} → {d['new']}"
        except NotFoundError:  # hedef silinmiş olabilir; kuyrukta yine görünsün
            title, detail = a.tool_name, str(a.args)
        items.append({"kind": "action", "id": str(a.id), "ticket_id": a.args.get("ticket_id"), "run_id": str(a.run_id),
                      "title": title, "detail": detail, "created_at": a.created_at})
    drafts = s.execute(select(TicketMessage.id, TicketMessage.ticket_id, TicketMessage.created_at, Ticket.subject)
                       .join(Ticket, Ticket.id == TicketMessage.ticket_id)
                       .where(TicketMessage.kind == MessageKind.DRAFT)
                       .order_by(TicketMessage.created_at).limit(QUEUE_LIMIT))
    for mid, tid, at, subject in drafts:
        items.append({"kind": "draft", "id": str(mid), "ticket_id": tid, "run_id": None,
                      "title": subject, "detail": "", "created_at": at})
    return sorted(items, key=lambda i: i["created_at"])[:QUEUE_LIMIT]


def _heat(s: Session) -> list[dict]:
    """Son 7 günün saatlik talep sayısı, en son talebin gününde biter.
    shortcut: 'şimdi' yerine en son talep; sentetik veri simülasyon tarihine (10 Kasım) göre üretildi.
    Canlı veride ikisi aynı güne düşer; panelden yeni talep açılırsa pencere o güne kayar."""
    last = s.scalar(select(func.max(Ticket.created_at)))
    if last is None:
        return []
    end = s.scalar(select(cast(func.timezone(TZ, last), Date)))
    start = end - timedelta(days=6)
    local = func.timezone(TZ, Ticket.created_at)
    day, hour = cast(local, Date), func.extract("hour", local)
    # Aralık koşulu (tenant_id, created_at) index'ini kullanır; gün eşlemesi saat dilimiyle Python'da.
    rows = s.execute(select(day, hour, func.count()).where(Ticket.created_at > last - timedelta(days=8))
                     .group_by(day, hour)).all()
    grid = {start + timedelta(days=i): [0] * 24 for i in range(7)}
    for d, h, n in rows:
        if d in grid:
            grid[d][int(h)] = n
    return [{"day": d, "hours": h} for d, h in grid.items()]


def _funnel(s: Session, week) -> dict:
    """Ajan görevi -> yazma önerisi -> insan onayı -> uygulandı (son 7 gün)."""
    counts = dict(s.execute(select(PendingAction.status, func.count()).where(PendingAction.created_at >= week)
                            .group_by(PendingAction.status)).all())
    n = lambda *st: sum(counts.get(x, 0) for x in st)  # noqa: E731
    return {"runs": _count(s, AgentRun, AgentRun.created_at >= week), "proposed": sum(counts.values()),
            "approved": n(ActionStatus.APPROVED, ActionStatus.EXECUTED, ActionStatus.FAILED),
            "executed": n(ActionStatus.EXECUTED), "failed": n(ActionStatus.FAILED),
            "rejected": n(ActionStatus.REJECTED), "pending": n(ActionStatus.PENDING)}


def _tools(s: Session, week) -> list[dict]:
    """Araç başına çağrı, ortanca süre ve hata (son 7 gün), en çok kullanılan önce."""
    is_err = AgentStep.type == StepType.ERROR
    rows = s.execute(select(AgentStep.tool_name,
                            func.count().filter(~is_err),
                            func.percentile_cont(0.5).within_group(AgentStep.latency_ms).filter(~is_err),
                            func.count().filter(is_err))
                     .where(AgentStep.created_at >= week, AgentStep.tool_name.is_not(None),
                            AgentStep.type.in_([StepType.TOOL_CALL, StepType.ERROR]))
                     .group_by(AgentStep.tool_name)).all()
    out = [{"name": n, "calls": c, "median_ms": None if m is None else round(m), "errors": e} for n, c, m, e in rows]
    return sorted(out, key=lambda t: -t["calls"])[:8]


def overview(s: Session) -> dict:
    now = s.scalar(select(func.now()))
    today = s.scalar(select(cast(func.timezone(TZ, func.now()), Date)))
    week, two_weeks = now - timedelta(days=7), now - timedelta(days=14)
    waits = (func.extract("epoch", PendingAction.decided_at - PendingAction.created_at) / 60)
    decided = (PendingAction.decided_at.is_not(None), PendingAction.decided_at >= week)
    wait = s.scalar(select(func.percentile_cont(0.5).within_group(waits)).where(*decided))
    # Dağılım grafiği için tek tek süreler (ortanca uzun kuyruğu gizler). shortcut: son 500 karar yeter.
    wait_list = [round(float(w), 1) for w in s.scalars(select(waits).where(*decided)
                                                       .order_by(PendingAction.decided_at.desc()).limit(500))]
    return {
        "pending_approvals": _count(s, PendingAction, PendingAction.status == ActionStatus.PENDING)
                             + _count(s, TicketMessage, TicketMessage.kind == MessageKind.DRAFT),
        "open_tickets": _count(s, Ticket, Ticket.status != TicketStatus.RESOLVED),
        "runs_7d": _count(s, AgentRun, AgentRun.created_at >= week),
        "runs_prev_7d": _count(s, AgentRun, AgentRun.created_at >= two_weeks, AgentRun.created_at < week),
        "approval_wait_minutes": None if wait is None else round(float(wait), 1),
        "runs_by_day": _runs_by_day(s, today),
        "queue": _queue(s),
        "heat": _heat(s),
        "funnel": _funnel(s, week),
        "tools": _tools(s, week),
        "waits": wait_list,
    }
