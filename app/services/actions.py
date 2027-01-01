"""Onay kapısı: bekleyen işlemler (pending_actions).

Kural kodda, prompt'ta değil: yazma araçları sadece propose() çağırır; kayıt değiştiren
tek yol approve() ve onu model değil, insan (panel / API) çağırır. Model ne yazarsa
yazsın, bu dosyadaki EXECUTORS'a onaysız ulaşamaz.
"""
import json
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from sqlalchemy import Text, and_, cast, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.errors import ConflictError, InvalidTransitionError, NotFoundError
from app.models.enums import ACTION_TRANSITIONS, TICKET_TRANSITIONS, ActionStatus, MessageKind, can_transition
from app.models.tables import PendingAction, Plan
from app.services import audit, jobs, webhooks
from app.services import customers as customers_service
from app.services import tickets as tickets_service

if TYPE_CHECKING:  # döngüsel import: araç kayıt defteri bu modülü kullanır
    from app.agent.tools.external import ExternalTool


def _check_ticket_status(s: Session, args: dict) -> None:
    t = tickets_service.get_ticket(s, args["ticket_id"])
    if args["status"] == t.status:
        raise InvalidTransitionError(f"Talep zaten {t.status} durumunda")
    if not can_transition(TICKET_TRANSITIONS, t.status, args["status"]):
        raise InvalidTransitionError(f"{t.status} -> {args['status']} geçişi izinli değil")


def _check_plan_change(s: Session, args: dict) -> None:
    _, plan = customers_service.get_customer_with_plan(s, args["customer_id"])
    codes = sorted(s.scalars(select(Plan.code)))  # plan kodları kiracının (RLS), sabit liste değil
    if args["plan_code"] not in codes:
        raise InvalidTransitionError(f"plan_code {args['plan_code']} bu şirkette yok; geçerli kodlar: {', '.join(codes)}")
    if plan.code == args["plan_code"]:
        raise InvalidTransitionError(f"Müşteri zaten {plan.code} planında")


def _check_triage(s: Session, args: dict) -> None:
    t = tickets_service.get_ticket(s, args["ticket_id"])
    if all(getattr(t, f) == args[f] for f in TRIAGE if f in args):
        raise InvalidTransitionError(f"Talep zaten bu değerlerde (öncelik {t.priority}, kategori {t.category})")


TRIAGE = {"priority": "Öncelik", "category": "Kategori"}

# Öneri anında kontrol: geçersiz öneri pending'e hiç düşmez, model hatayı hemen görür.
CHECKS = {
    "update_ticket_status": _check_ticket_status,
    "change_customer_plan": _check_plan_change,
    "update_ticket_triage": _check_triage,
    "add_internal_note": lambda s, a: tickets_service.get_ticket(s, a["ticket_id"]),  # talep var mı
}

# Onaydan sonra uygulama. Servisler aynı kuralları bir kez daha kontrol eder
# (öneri ile onay arasında veri değişmiş olabilir).
EXECUTORS = {
    "update_ticket_status": lambda s, a, who, why: tickets_service.update_ticket(
        s, a["ticket_id"], status=a["status"]),
    "change_customer_plan": lambda s, a, who, why: customers_service.change_plan(
        s, a["customer_id"], a["plan_code"], changed_by=who, reason=why),
    "update_ticket_triage": lambda s, a, who, why: tickets_service.update_ticket(
        s, a["ticket_id"], priority=a.get("priority"), category=a.get("category")),
    "add_internal_note": lambda s, a, who, why: tickets_service.add_message(
        s, a["ticket_id"], kind=MessageKind.INTERNAL_NOTE, author="OpsAgent", body=a["body"]),
}


def propose(s: Session, run_id: uuid.UUID, tool_name: str, args: dict,
            reason: str) -> PendingAction:
    CHECKS[tool_name](s, args)
    action = PendingAction(run_id=run_id, tool_name=tool_name, args=args, reason=reason)
    s.add(action)
    s.flush()
    return action


UNRESOLVED = (ActionStatus.PENDING, ActionStatus.APPROVED, ActionStatus.UNKNOWN)  # run bunların sonucunu bekler
NEEDS_HUMAN = (ActionStatus.PENDING, ActionStatus.UNKNOWN)  # onay kuyruğunda görünür


def propose_external(s: Session, run_id: uuid.UUID, tool_name: str, ext: "ExternalTool", args: dict,
                     reason: str) -> PendingAction:
    """Kiracının sistemindeki işlem (Aşama 11). Aynı işlem sonuçlanmadan ikinci kez önerilemez: ikinci öneri
    ayrı bir tekrar önleme anahtarı taşırdı ve karşı sistem onu yeni işlem sayardı."""
    if s.scalar(select(PendingAction.id).where(
            PendingAction.tool_name == tool_name, PendingAction.args == args,
            or_(PendingAction.status.in_(UNRESOLVED),
                and_(PendingAction.run_id == run_id, PendingAction.status == ActionStatus.EXECUTED))).limit(1)):
        raise ConflictError("Aynı işlem zaten önerilmiş ya da uygulanmış; yeniden önerme.")
    action = PendingAction(run_id=run_id, tool_name=tool_name, args=args, reason=reason, external={
        "server_id": ext.server_id, "server": ext.server, "url": ext.endpoint.url, "tool": ext.tool})
    s.add(action)
    s.flush()
    return action


def get(s: Session, action_id: uuid.UUID) -> PendingAction:
    action = s.get(PendingAction, action_id)
    if action is None:
        raise NotFoundError(f"Bekleyen işlem {action_id} bulunamadı")
    return action


def list_pending(s: Session) -> list[PendingAction]:
    return list(s.scalars(select(PendingAction).where(PendingAction.status.in_(NEEDS_HUMAN))
                          .order_by(PendingAction.created_at)))


def done_before(s: Session, action: PendingAction) -> datetime | None:
    """Karar bekleyen dış işlemin aynısı (harf farkı sayılmaz) daha önce uygulandıysa onay zamanı.
    Engellemez: ikinci iade gerçekten istenmiş olabilir, kararı insan verir."""
    if action.external is None or action.status not in NEEDS_HUMAN:
        return None
    this = aliased(PendingAction)
    return s.scalar(select(func.max(PendingAction.decided_at)).join(this, this.id == action.id).where(
        PendingAction.status == ActionStatus.EXECUTED, PendingAction.tool_name == this.tool_name,
        func.lower(cast(PendingAction.args, Text)) == func.lower(cast(this.args, Text))))


def _decide(s: Session, action_id: uuid.UUID, target: ActionStatus, who: str) -> PendingAction:
    # FOR UPDATE: aynı anda gelen ikinci onay, birincisi bitene kadar bekler ve PENDING olmadığını görür.
    action = s.scalar(select(PendingAction).where(PendingAction.id == action_id).with_for_update())
    if action is None:
        raise NotFoundError(f"Bekleyen işlem {action_id} bulunamadı")
    if not can_transition(ACTION_TRANSITIONS, action.status, target):
        raise InvalidTransitionError(f"İşlem zaten {action.status}")
    action.status = target
    action.decided_by = who[:100]
    action.decided_at = datetime.now(timezone.utc)
    return action


def approve(s: Session, action_id: uuid.UUID, decided_by: str) -> PendingAction:
    action = _decide(s, action_id, ActionStatus.APPROVED, decided_by)
    action.receipt = _receipt(s, action)
    if action.external is not None:  # ağ çağrısı istek içinde yapılmaz; worker gönderir
        s.flush()
        jobs.enqueue(s, "external_action", {"action_id": str(action.id)})
        audit.record(s, audit.ACTION_APPROVED, "action", action.id, {"status": "PENDING"}, {"status": "APPROVED"})
        return action
    try:
        # Savepoint: uygulama yarıda hata verirse sadece o değişiklik geri alınır,
        # "onaylandı ama başarısız" kaydı yine yazılır.
        with s.begin_nested():
            EXECUTORS[action.tool_name](s, action.args, decided_by, action.reason)
        action.status = ActionStatus.EXECUTED
    except Exception as e:  # noqa: BLE001 — her hata FAILED olarak kayda geçer, insana gösterilir
        action.status = ActionStatus.FAILED
        action.decision_note = getattr(e, "message", str(e))
    s.flush()
    if action.status == ActionStatus.EXECUTED:  # FAILED işlem dışarıya "oldu" diye gitmez
        announce(s, action)
    audit.record(s, audit.ACTION_APPROVED, "action", action.id, {"status": "PENDING"},
                 {"status": str(action.status), "note": action.decision_note})
    return action


def announce(s: Session, action: PendingAction) -> None:
    a = action.args
    webhooks.emit(s, "action.executed", {
        "action_id": str(action.id), "tool_name": action.tool_name, "args": a, "decided_by": action.decided_by,
        **{k: a[k] for k in ("ticket_id", "customer_id") if k in a}})


def reject(s: Session, action_id: uuid.UUID, decided_by: str, note: str) -> PendingAction:
    if not note.strip():
        raise ValueError("Ret gerekçesi boş olamaz")  # ajan neden reddedildiğini bilmeli
    action = _decide(s, action_id, ActionStatus.REJECTED, decided_by)
    action.receipt = _receipt(s, action)
    action.decision_note = note.strip()
    s.flush()
    audit.record(s, audit.ACTION_REJECTED, "action", action.id, {"status": "PENDING"},
                 {"status": str(action.status), "note": action.decision_note})
    return action


def _receipt(s: Session, action: PendingAction) -> dict | None:
    try:
        return describe(s, action)
    except NotFoundError:  # hedef bu arada silinmiş: karar yine kaydedilir
        return None


def describe(s: Session, action: PendingAction) -> dict:
    """Onay kutusu için: neyi, hangi alanda, eski -> yeni değer. Karardan sonra o anki fiş gösterilir."""
    if action.receipt is not None:
        return action.receipt
    a = action.args
    if (ext := action.external) is not None:
        return {"target": f"{ext['server']} ({urlsplit(ext['url']).hostname})", "field": ext["tool"], "old": "",
                "new": "\n".join(f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}"
                                 for k, v in a.items())}
    if action.tool_name == "update_ticket_status":
        t = tickets_service.get_ticket(s, a["ticket_id"])
        return {"target": f"Talep #{t.id}", "field": "Durum", "old": str(t.status), "new": a["status"]}
    if action.tool_name == "update_ticket_triage":
        t = tickets_service.get_ticket(s, a["ticket_id"])
        fields = [f for f in TRIAGE if f in a]
        return {"target": f"Talep #{t.id}", "field": ", ".join(TRIAGE[f] for f in fields),
                "old": ", ".join(str(getattr(t, f)) for f in fields), "new": ", ".join(a[f] for f in fields)}
    if action.tool_name == "add_internal_note":
        t = tickets_service.get_ticket(s, a["ticket_id"])
        return {"target": f"Talep #{t.id}", "field": "İç not", "old": "", "new": a["body"]}
    c, plan = customers_service.get_customer_with_plan(s, a["customer_id"])
    return {"target": f"Müşteri #{c.id} {c.company_name}", "field": "Plan", "old": plan.code,
            "new": a["plan_code"]}
