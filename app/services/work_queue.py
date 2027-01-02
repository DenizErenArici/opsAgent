"""İş kuyruğu (Aşama 7, DECISIONS #85): insanın bakması gereken işler tek listede, acil olan önce.

Liste saklanmaz, kayıtlardan okunur: bekleyen öneriler, onaylanmamış taslaklar, başarısız ajan görevleri. Karar verilen
iş kendiliğinden düşer. Saklanan tek şey kimin üstlendiği (work_claims). Üstlenmek bilgi içindir, kilit değil: başkası
yine karar verebilir; aynı işe iki karar yazılmasını actions.py'deki satır kilidi engeller.
"""
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import BigInteger, String, case, cast, delete, false, func, or_, select, true, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from app.core.auth import Principal
from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.models.enums import ActionStatus, MessageKind, Priority, RunStatus, TicketStatus
from app.models.tables import AgentRun, PendingAction, Ticket, TicketMessage, WorkClaim
from app.services import actions, customers

LIMIT = 100
FAILED_WINDOW = timedelta(days=7)  # eski başarısız görev iş değil, geçmiş
# Talebi olmayan iş ortada: ne kadar acil olduğu bilinmiyor.
URGENCY = case((Ticket.priority == Priority.HIGH, 0), (Ticket.priority == Priority.LOW, 2), else_=1)


def _open_actions():
    return PendingAction.status.in_(actions.NEEDS_HUMAN)


def _open_drafts():
    return TicketMessage.kind == MessageKind.DRAFT


def _open_runs():
    """Başarısız görev; aynı talepte sonradan açılan görev yürüdüyse ya da biri kapattıysa iş kalmamıştır."""
    later = aliased(AgentRun)
    return (AgentRun.status == RunStatus.FAILED,
            AgentRun.created_at >= datetime.now(timezone.utc) - FAILED_WINDOW,
            ~select(later.id).where(later.target_ticket_id == AgentRun.target_ticket_id, later.created_at > AgentRun.created_at,
                                    later.status.not_in((RunStatus.FAILED, RunStatus.CANCELLED))).exists(),
            ~select(WorkClaim.id).where(WorkClaim.kind == "run", WorkClaim.ref == cast(AgentRun.id, String),
                                        WorkClaim.closed_at.is_not(None)).exists())


def _item(kind: str, key, created_at, urgency: int, ticket, *, title: str, detail: str = "", run_id=None) -> dict:
    tid, channel, priority = ticket
    return {"kind": kind, "id": str(key), "ticket_id": tid, "run_id": run_id and str(run_id), "title": title,
            "detail": detail, "created_at": created_at, "channel": channel, "priority": priority, "urgency": urgency}


def _actions(s: Session, tk: tuple, limit: int) -> list[dict]:
    # Talep: görev bir talebe bağlıysa o, değilse argümandaki numara. Dış araçta argüman metin de olabilir.
    arg = PendingAction.args["ticket_id"].astext
    number = case((arg.regexp_match(r"^\d{1,18}$"), cast(arg, BigInteger)))
    urgency = case((PendingAction.status == ActionStatus.UNKNOWN, 0), else_=URGENCY)  # dışarıda yapılmış olabilir
    # Talep satır olarak gelir: describe() aynı oturumda s.get ile sorgusuz bulur. Müşteri ve planı da toplu okunur.
    rows = s.execute(select(PendingAction, urgency, Ticket)
                     .join(AgentRun, AgentRun.id == PendingAction.run_id)
                     .outerjoin(Ticket, Ticket.id == func.coalesce(AgentRun.target_ticket_id, number))
                     .where(_open_actions(), *tk).order_by(urgency, PendingAction.created_at).limit(limit)).all()
    owners = customers.with_plans(s, {a.args["customer_id"] for a, *_ in rows if a.tool_name == "change_customer_plan"})
    out = []
    for a, urgent, t in rows:
        ticket = (t.id, t.channel, t.priority) if t else (None, None, None)
        try:
            d = actions.describe(s, a, owners)
            title, detail = d["target"], f"{d['field']}: " + (f"{d['old']} → {d['new']}" if d["old"] else d["new"])
        except NotFoundError:  # hedef silinmiş olabilir; kuyrukta yine görünsün
            title, detail = a.tool_name, str(a.args)
        out.append(_item("action", a.id, a.created_at, urgent, ticket, title=title, detail=detail, run_id=a.run_id))
    return out


def _drafts(s: Session, tk: tuple, limit: int) -> list[dict]:
    rows = s.execute(select(TicketMessage.id, TicketMessage.created_at, Ticket.subject, URGENCY, Ticket.id, Ticket.channel,
                            Ticket.priority)
                     .join(Ticket, Ticket.id == TicketMessage.ticket_id)
                     .where(_open_drafts(), Ticket.status != TicketStatus.WITHDRAWN, *tk)
                     .order_by(URGENCY, TicketMessage.created_at).limit(limit))
    return [_item("draft", mid, at, urgent, ticket, title=subject) for mid, at, subject, urgent, *ticket in rows]


def _runs(s: Session, limit: int) -> list[dict]:
    rows = s.execute(select(AgentRun, URGENCY, Ticket.id, Ticket.channel, Ticket.priority)
                     .outerjoin(Ticket, Ticket.id == AgentRun.target_ticket_id)
                     .where(*_open_runs()).order_by(URGENCY, AgentRun.created_at).limit(limit)).all()
    return [_item("run", r.id, r.created_at, urgent, ticket, title=r.question, detail=r.failure_code or "", run_id=r.id)
            for r, urgent, *ticket in rows]


def items(s: Session, *, tk: tuple = (), limit: int = LIMIT, runs: bool = True) -> list[dict]:
    """Acil önce, aynı aciliyette en çok bekleyen önce. Her kaynak bu sırayla en çok `limit` satır verir:
    birleşimin ilk `limit` satırı doğrudur."""
    out = _actions(s, tk, limit) + _drafts(s, tk, limit) + (_runs(s, limit) if runs else [])
    return sorted(out, key=lambda i: (i["urgency"], i["created_at"]))[:limit]


def board(s: Session, p: Principal) -> dict:
    """Sayfanın verisi: işler + üstlenen kişi."""
    rows = items(s, limit=LIMIT + 1)
    shown = rows[:LIMIT]
    keys = [(i["kind"], i["id"]) for i in shown]
    held = {(c.kind, c.ref): c for c in s.scalars(select(WorkClaim).where(tuple_(WorkClaim.kind, WorkClaim.ref).in_(keys)))}
    for i in shown:
        c = held.get((i["kind"], i["id"]))
        i["claim"] = c and {"by": c.display, "at": c.claimed_at, "mine": p.user_id is not None and c.user_id == p.user_id}
    return {"items": shown, "more": len(rows) > LIMIT}


def _require_open(s: Session, kind: str, ref: str) -> None:
    try:
        key = int(ref) if kind == "draft" else uuid.UUID(ref)
    except ValueError:
        key = None
    model, where = {"action": (PendingAction, (_open_actions(),)), "draft": (TicketMessage, (_open_drafts(),)),
                    "run": (AgentRun, _open_runs())}[kind]
    if key is None or s.scalar(select(model.id).where(model.id == key, *where)) is None:
        raise NotFoundError("Bu iş kuyrukta yok; başkası bitirmiş olabilir.")


def _write(s: Session, p: Principal, kind: str, ref: str, *, force: bool, **extra) -> bool:
    """Tek deyimle yazar: iki kişi aynı anda üstlenirse biri kazanır, öteki False alır."""
    if p.user_id is None:
        raise ForbiddenError("İş üstlenmek kişiye bağlıdır; API anahtarıyla yapılamaz.")
    _require_open(s, kind, ref)
    mine = {"user_id": p.user_id, "display": p.display, "claimed_at": func.now(), **extra}
    return s.scalar(insert(WorkClaim).values(kind=kind, ref=ref, **mine).on_conflict_do_update(
        index_elements=["tenant_id", "kind", "ref"], set_=mine,
        where=or_(WorkClaim.user_id == p.user_id, true() if force else false())).returning(WorkClaim.id)) is not None


def claim(s: Session, p: Principal, kind: str, ref: str, *, take_over: bool = False) -> None:
    if not _write(s, p, kind, ref, force=take_over):
        holder = s.scalar(select(WorkClaim.display).where(WorkClaim.kind == kind, WorkClaim.ref == ref))
        raise ConflictError(f"Bu işi {holder} üstlenmiş.")


def release(s: Session, p: Principal, kind: str, ref: str) -> None:
    s.execute(delete(WorkClaim).where(WorkClaim.kind == kind, WorkClaim.ref == ref, WorkClaim.user_id == p.user_id,
                                      WorkClaim.closed_at.is_(None)))


def close_run(s: Session, p: Principal, ref: str) -> None:
    """Başarısız görev için yapılacak bir şey kalmadı: kuyruktan düşer, görev kaydı değişmez."""
    _write(s, p, "run", ref, force=True, closed_at=func.now())
