"""Genel bakış (Aşama 3): panelin ana ekranı. İnsanın neyi beklediği (onay kuyruğu, onay süresi)
ve ajanın ne yaptığı. Her sorgu kiracı filtreli (ORM + RLS).
Tarih aralığı (`days`: 7/30/90 ya da None = tümü) sayıları, huniyi, araçları, beklemeleri ve ısı haritasını
süzer; kuyruk, açık talep ve 14 günlük görev grafiği (Kalite sayfası) anlık durumdur, aralıktan bağımsız.
Kanal ve kategori talebin alanlarıdır: seçilince görev sayıları sadece talebe bağlı görevleri içerir
(`_run_scope`). 14 günlük görev grafiği filtreyi kullanmaz."""
import re
from collections import Counter
from datetime import timedelta

from sqlalchemy import BigInteger, Date, and_, case, cast, distinct, exists, func, or_, select, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.agent import citations
from app.core.errors import NotFoundError
from app.models.enums import ActionStatus, MessageKind, RunStatus, StepType, TicketStatus
from app.models.tables import AgentRun, AgentStep, Article, PendingAction, Ticket, TicketMessage
from app.services import actions

TZ = "Europe/Istanbul"  # gün sınırı kullanıcının gününe göre (UTC'de gece 21:00'de gün değişirdi)
DAYS = 14
QUEUE_LIMIT = 20
_BUCKET = {RunStatus.DONE: "done", RunStatus.WAITING_APPROVAL: "waiting",
           RunStatus.FAILED: "failed", RunStatus.RUNNING: "running"}

CLOSED = (TicketStatus.RESOLVED, TicketStatus.WITHDRAWN)
LIVE = AgentRun.status != RunStatus.CANCELLED  # vazgeçilen görev hiçbir sayıya girmez


def _run_scope(tk: tuple) -> tuple:
    """Talep filtresi (kanal, kategori) görev üzerinde: bağlı olduğu talep filtreye uyan görevler."""
    return (exists().where(Ticket.id == AgentRun.target_ticket_id, *tk),) if tk else ()


def _child_scope(model, tk: tuple) -> tuple:
    """Aynı filtre, göreve bağlı satırlarda (adım, öneri)."""
    return (model.run_id.in_(select(AgentRun.id).where(*_run_scope(tk))),) if tk else ()


def _queue_scope(tk: tuple) -> tuple:
    """Kuyruktaki öneri: görevi bağlı olmasa da argümanındaki talep filtreye uyuyorsa görünür."""
    if not tk:
        return ()
    arg = PendingAction.args["ticket_id"].astext  # dış araçta her şey olabilir: sayı değilse çevrilmez
    number = case((arg.regexp_match(r"^\d{1,18}$"), cast(arg, BigInteger)))
    return (or_(*_child_scope(PendingAction, tk), exists().where(Ticket.id == number, *tk)),)


def _count(s: Session, model, *where) -> int:
    return s.scalar(select(func.count()).select_from(model).where(*where))


def _runs_by_day(s: Session, today) -> list[dict]:
    day = cast(func.timezone(TZ, AgentRun.created_at), Date)
    start = today - timedelta(days=DAYS - 1)
    rows = s.execute(select(day, AgentRun.status, func.count()).where(day >= start, LIVE)
                     .group_by(day, AgentRun.status)).all()
    days = {start + timedelta(days=i): dict.fromkeys(_BUCKET.values(), 0) for i in range(DAYS)}
    for d, status, n in rows:
        if d in days:
            days[d][_BUCKET[RunStatus(status)]] += n
    return [{"day": d, **v} for d, v in days.items()]


def _queue(s: Session, tk: tuple) -> list[dict]:
    """Onay bekleyen her şey, en eski önce (bekleme uzadıkça yukarı çıkar)."""
    items = []
    pending = s.scalars(select(PendingAction).where(PendingAction.status.in_(actions.NEEDS_HUMAN), *_queue_scope(tk))
                        .order_by(PendingAction.created_at).limit(QUEUE_LIMIT)).all()
    # Talebin kanalı (panelde ikon): öneriler talebe args üzerinden bağlı, tek sorguda toplanır.
    ids = {a.args.get("ticket_id") for a in pending} - {None}
    channel = dict(s.execute(select(Ticket.id, Ticket.channel).where(Ticket.id.in_(ids))).all()) if ids else {}
    for a in pending:
        try:
            d = actions.describe(s, a)
            title, detail = d["target"], f"{d['field']}: " + (f"{d['old']} → {d['new']}" if d["old"] else d["new"])
        except NotFoundError:  # hedef silinmiş olabilir; kuyrukta yine görünsün
            title, detail = a.tool_name, str(a.args)
        items.append({"kind": "action", "id": str(a.id), "ticket_id": a.args.get("ticket_id"), "run_id": str(a.run_id),
                      "title": title, "detail": detail, "created_at": a.created_at,
                      "channel": channel.get(a.args.get("ticket_id"))})
    drafts = s.execute(select(TicketMessage.id, TicketMessage.ticket_id, TicketMessage.created_at, Ticket.subject,
                              Ticket.channel)
                       .join(Ticket, Ticket.id == TicketMessage.ticket_id)
                       .where(TicketMessage.kind == MessageKind.DRAFT, Ticket.status != TicketStatus.WITHDRAWN, *tk)
                       .order_by(TicketMessage.created_at).limit(QUEUE_LIMIT))
    for mid, tid, at, subject, ch in drafts:
        items.append({"kind": "draft", "id": str(mid), "ticket_id": tid, "run_id": None,
                      "title": subject, "detail": "", "created_at": at, "channel": ch})
    return sorted(items, key=lambda i: i["created_at"])[:QUEUE_LIMIT]


def _heat(s: Session, since, tk: tuple) -> list[list[int]]:
    """Aralıktaki talepler, haftanın günü (Pzt=0) × yerel saat: hangi gün/saatte yük birikiyor."""
    local = func.timezone(TZ, Ticket.created_at)
    dow, hour = func.extract("isodow", local), func.extract("hour", local)
    q = select(dow, hour, func.count()).where(*tk).group_by(dow, hour)
    if since is not None:  # aralık koşulu (tenant_id, created_at) index'ini kullanır
        q = q.where(Ticket.created_at >= since)
    grid = [[0] * 24 for _ in range(7)]
    for d, h, n in s.execute(q).all():
        grid[int(d) - 1][int(h)] = n
    return grid


def _topics(s: Session, since, days: int | None, tk: tuple) -> list[dict]:
    """Aralıkta gelen talepler kategoriye göre, en çok gelen önce; `prev` aynı uzunluktaki önceki dönem."""
    now_ = Ticket.created_at >= since if since is not None else true()
    q = select(Ticket.category, func.count().filter(now_), func.count().filter(now_, Ticket.status.not_in(CLOSED)),
               func.count().filter(~now_)).where(*tk).group_by(Ticket.category)
    if since is not None:
        q = q.where(Ticket.created_at >= since - timedelta(days=days))
    out = [{"category": c, "count": n, "open": o, "prev": None if since is None else p} for c, n, o, p in s.execute(q)]
    return sorted((t for t in out if t["count"]), key=lambda t: -t["count"])


def _funnel(s: Session, since, tk: tuple) -> dict:
    """Ajan görevi -> yazma önerisi -> insan onayı -> uygulandı (aralıkta)."""
    counts = dict(s.execute(select(PendingAction.status, func.count())
                            .where(PendingAction.status != ActionStatus.CANCELLED, *_after(PendingAction, since),
                                   *_child_scope(PendingAction, tk))
                            .group_by(PendingAction.status)).all())
    n = lambda *st: sum(counts.get(x, 0) for x in st)  # noqa: E731
    return {"runs": _count(s, AgentRun, LIVE, *_after(AgentRun, since), *_run_scope(tk)), "proposed": sum(counts.values()),
            "approved": n(ActionStatus.APPROVED, ActionStatus.EXECUTED, ActionStatus.FAILED, ActionStatus.UNKNOWN,
                          ActionStatus.UNDONE),
            "executed": n(ActionStatus.EXECUTED), "failed": n(ActionStatus.FAILED),
            "undone": n(ActionStatus.UNDONE),
            "rejected": n(ActionStatus.REJECTED), "pending": n(ActionStatus.PENDING)}


def _tools(s: Session, since, tk: tuple) -> list[dict]:
    """Araç başına çağrı, ortanca süre ve hata (aralıkta), en çok kullanılan önce."""
    is_err = AgentStep.type == StepType.ERROR
    rows = s.execute(select(AgentStep.tool_name,
                            func.count().filter(~is_err),
                            func.percentile_cont(0.5).within_group(AgentStep.latency_ms).filter(~is_err),
                            func.count().filter(is_err))
                     .where(*_after(AgentStep, since), *_child_scope(AgentStep, tk), AgentStep.tool_name.is_not(None),
                            AgentStep.type.in_([StepType.TOOL_CALL, StepType.ERROR]))
                     .group_by(AgentStep.tool_name)).all()
    out = [{"name": n, "calls": c, "median_ms": None if m is None else round(m), "errors": e} for n, c, m, e in rows]
    return sorted(out, key=lambda t: -t["calls"])[:8]


_SECTION = re.compile(r"\s*§\d+$")  # "Başlık §2" -> "Başlık" (bayat sonuçta § zaten yok)
ANSWER_LIMIT = 2000


def article_usage(s: Session, since, limit: int = 6, tk: tuple = ()) -> list[dict]:
    """Makale başına kaç run'da arama sonucu olarak geldi (retrieved) ve kaçında cevapta kaynak
    gösterildi (cited). Ref = başlık: makale yeniden adlandırılırsa eski kayıtlar eşleşmez."""
    e = func.jsonb_array_elements(AgentStep.output["results"], type_=JSONB).column_valued("e", joins_implicitly=True)
    title = func.regexp_replace(e["ref"].astext, r"\s*§\d+$", "")
    retrieved = Counter({citations.norm(t): n for t, n in s.execute(
        select(title, func.count(distinct(AgentStep.run_id))).select_from(AgentStep)
        .where(AgentStep.tool_name == "search_docs", AgentStep.type == StepType.TOOL_CALL, *_after(AgentStep, since),
               *_child_scope(AgentStep, tk))
        .group_by(title)).all()})
    cited = Counter()
    # shortcut: son ANSWER_LIMIT cevap taranır (Python'da regex); kiracı başına run sayısı bunu aşarsa SQL'e taşı.
    for answer in s.scalars(select(AgentRun.answer).where(AgentRun.answer.contains("[Kaynak"), *_after(AgentRun, since),
                                                           *_run_scope(tk))
                            .order_by(AgentRun.created_at.desc()).limit(ANSWER_LIMIT)):
        cited.update({citations.norm(_SECTION.sub("", r)) for r in citations.cited(answer)})
    articles = {citations.norm(t): (i, t) for i, t in s.execute(select(Article.id, Article.title))}
    out = [{"id": articles[k][0], "title": articles[k][1], "retrieved": retrieved[k], "cited": cited[k]}
           for k in retrieved.keys() | cited.keys() if k in articles]
    return sorted(out, key=lambda a: (-a["retrieved"], -a["cited"], a["title"]))[:limit]


def _after(model, since) -> tuple:
    return () if since is None else (model.created_at >= since,)


def overview(s: Session, days: int | None = 30, *, channel: str | None = None, category: str | None = None) -> dict:
    tk = tuple(col == v for col, v in ((Ticket.channel, channel), (Ticket.category, category)) if v)
    now = s.scalar(select(func.now()))
    today = s.scalar(select(cast(func.timezone(TZ, func.now()), Date)))
    since = None if days is None else now - timedelta(days=days)
    waits = (func.extract("epoch", PendingAction.decided_at - PendingAction.created_at) / 60)
    decided = (PendingAction.decided_at.is_not(None),
               *(() if since is None else (PendingAction.decided_at >= since,)), *_child_scope(PendingAction, tk))
    wait = s.scalar(select(func.percentile_cont(0.5).within_group(waits)).where(*decided))
    # Dağılım grafiği için tek tek süreler (ortanca uzun kuyruğu gizler). shortcut: son 500 karar yeter.
    wait_list = [round(float(w), 1) for w in s.scalars(select(waits).where(*decided)
                                                       .order_by(PendingAction.decided_at.desc()).limit(500))]
    prev = None if since is None else _count(s, AgentRun, LIVE, AgentRun.created_at >= since - timedelta(days=days),
                                             AgentRun.created_at < since, *_run_scope(tk))
    return {
        "range_days": days,
        # Yeni şirket (talep ve makale yok): panel "İlk adımlar" kutusunu gösterir.
        "getting_started": not s.scalar(select(select(Ticket.id).exists() | select(Article.id).exists())),
        "pending_approvals": _count(s, PendingAction, PendingAction.status.in_(actions.NEEDS_HUMAN), *_queue_scope(tk))
                             + _count(s, TicketMessage, TicketMessage.kind == MessageKind.DRAFT,
                                      TicketMessage.ticket.has(and_(Ticket.status != TicketStatus.WITHDRAWN, *tk))),
        "open_tickets": _count(s, Ticket, Ticket.status.not_in(CLOSED), *tk),
        "runs": _count(s, AgentRun, LIVE, *_after(AgentRun, since), *_run_scope(tk)),
        "runs_prev": prev,
        "approval_wait_minutes": None if wait is None else round(float(wait), 1),
        "runs_by_day": _runs_by_day(s, today),
        "queue": _queue(s, tk),
        "heat": _heat(s, since, tk),
        "topics": _topics(s, since, days, tk),
        "funnel": _funnel(s, since, tk),
        "tools": _tools(s, since, tk),
        "waits": wait_list,
        "articles": article_usage(s, since, tk=tk),
    }
