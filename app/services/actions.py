"""Onay kapısı: bekleyen işlemler (pending_actions).

Kural kodda, prompt'ta değil: yazma araçları sadece propose() çağırır; kayıt değiştiren
tek yol approve() ve onu model değil, insan (panel / API) çağırır. Model ne yazarsa
yazsın, bu dosyadaki EXECUTORS'a onaysız ulaşamaz.
"""
import json
import textwrap
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from sqlalchemy import Text, and_, cast, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.agent.masking import Masker
from app.core.errors import ConflictError, InvalidTransitionError, NotFoundError
from app.models.enums import ACTION_TRANSITIONS, TICKET_TRANSITIONS, ActionStatus, MessageKind, can_transition
from app.models.tables import AgentRun, McpServer, PendingAction, Plan, Subscription
from app.services import audit, jobs, mail_rules, webhooks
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


def _change_ticket(s: Session, a: dict, who: str, why: str) -> dict:
    t = tickets_service.lock_ticket(s, a["ticket_id"])
    old = {f: str(getattr(t, f)) for f in ("status", *TRIAGE) if f in a and a[f] != getattr(t, f)}
    tickets_service.update_ticket(s, t.id, **{f: a[f] for f in old})
    return old


def _change_plan(s: Session, a: dict, who: str, why: str) -> dict:
    _, old = customers_service.get_customer_with_plan(s, a["customer_id"])
    sub = customers_service.change_plan(s, a["customer_id"], a["plan_code"], changed_by=who, reason=why)
    return {"plan_code": old.code, "subscription_id": sub.id}


def _add_note(s: Session, a: dict, who: str, why: str) -> dict:
    return {"message_id": tickets_service.add_message(
        s, a["ticket_id"], kind=MessageKind.INTERNAL_NOTE, author="OpsAgent", body=a["body"]).id}


# Onaydan sonra uygulama. Servisler aynı kuralları bir kez daha kontrol eder
# (öneri ile onay arasında veri değişmiş olabilir). Dönen değer geri alma için saklanır (pending_actions.undo).
EXECUTORS = {
    "update_ticket_status": _change_ticket,
    "change_customer_plan": _change_plan,
    "update_ticket_triage": _change_ticket,
    "add_internal_note": _add_note,
}


# Geri alma: kayıt hâlâ işlemin bıraktığı haldeyse eski değeri yazar ve True döner; sonradan değiştiyse False.
def _restore_ticket(s: Session, a: dict, old: dict, who: str, why: str) -> bool:
    t = tickets_service.lock_ticket(s, a["ticket_id"])
    if any(getattr(t, f) != a[f] for f in old):
        return False
    tickets_service.update_ticket(s, t.id, **old, undo=True)
    return True


def _restore_plan(s: Session, a: dict, old: dict, who: str, why: str) -> bool:
    sub = s.get(Subscription, old["subscription_id"], with_for_update=True)
    if sub is None or sub.ended_at is not None:
        return False
    customers_service.change_plan(s, a["customer_id"], old["plan_code"], changed_by=who,
                                  reason=f"Geri alındı: {why}" if why else "Geri alındı")
    return True


UNDOERS = {
    "update_ticket_status": _restore_ticket,
    "change_customer_plan": _restore_plan,
    "update_ticket_triage": _restore_ticket,
    "add_internal_note": lambda s, a, old, who, why: tickets_service.remove_note(s, old["message_id"], why),
}


def propose(s: Session, run_id: uuid.UUID, tool_name: str, args: dict,
            reason: str) -> PendingAction:
    external = None
    if tool_name == mail_rules.TOOL:  # dışarı gider: onaydan sonra worker gönderir (external_actions)
        external = mail_rules.target(s, run_id, args)
    else:
        CHECKS[tool_name](s, args)
    action = PendingAction(run_id=run_id, tool_name=tool_name, args=args, reason=reason, external=external)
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
    if action.tool_name == mail_rules.TOOL:
        return mail_rules.forwarded_at(s, action)
    this = aliased(PendingAction)
    return s.scalar(select(func.max(PendingAction.decided_at)).join(this, this.id == action.id).where(
        PendingAction.status == ActionStatus.EXECUTED, PendingAction.tool_name == this.tool_name,
        func.lower(cast(PendingAction.args, Text)) == func.lower(cast(this.args, Text))))


def lock_run(s: Session, run_id: uuid.UUID) -> AgentRun | None:
    """Run satırını kilitler ve güncel halini okur. Sıra her yerde önce run, sonra öneri, sonra talep (kilitlenme
    olmasın). key_share: çalışan worker'ın adım yazmasını (FK) engellemez ve onu beklemez."""
    return s.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update(key_share=True)
                    .execution_options(populate_existing=True))


def _locked(s: Session, action_id: uuid.UUID) -> PendingAction:
    action = s.scalar(select(PendingAction).where(PendingAction.id == action_id).with_for_update()
                      .execution_options(populate_existing=True))
    if action is None:
        raise NotFoundError(f"Bekleyen işlem {action_id} bulunamadı")
    return action


def _decide(s: Session, action_id: uuid.UUID, target: ActionStatus, who: str) -> PendingAction:
    # Kilit: aynı anda gelen ikinci onay ya da "Vazgeç", birincisi bitene kadar bekler ve güncel durumu görür.
    lock_run(s, get(s, action_id).run_id)
    action = _locked(s, action_id)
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
        audit.record(s, audit.ACTION_APPROVED, "action", action.id, {"status": "PENDING"},
                     {"status": "APPROVED", **audit_args(action)})
        return action
    try:
        # Savepoint: uygulama yarıda hata verirse sadece o değişiklik geri alınır,
        # "onaylandı ama başarısız" kaydı yine yazılır.
        with s.begin_nested():
            action.undo = EXECUTORS[action.tool_name](s, action.args, decided_by, action.reason) or None
        action.status = ActionStatus.EXECUTED
    except Exception as e:  # noqa: BLE001 — her hata FAILED olarak kayda geçer, insana gösterilir
        action.status = ActionStatus.FAILED
        action.decision_note = getattr(e, "message", str(e))
    s.flush()
    if action.status == ActionStatus.EXECUTED:  # FAILED işlem dışarıya "oldu" diye gitmez
        announce(s, action)
    audit.record(s, audit.ACTION_APPROVED, "action", action.id, {"status": "PENDING"},
                 {"status": str(action.status), **({"note": action.decision_note} if action.decision_note else {}),
                  **audit_args(action)})
    return action


def undo(s: Session, action_id: uuid.UUID, who: str, note: str = "") -> PendingAction:
    """Onaylanıp uygulanan iç işlemi geri alır (ajan yanlış anladıysa). Dış sisteme gidene dokunamaz."""
    action = _locked(s, action_id)
    if action.external is not None:
        raise ConflictError("Dış sisteme giden işlem buradan geri alınamaz")
    if not can_transition(ACTION_TRANSITIONS, action.status, ActionStatus.UNDONE):
        raise InvalidTransitionError(f"İşlem {action.status} durumunda; geri alınamaz")
    if not action.undo:
        raise ConflictError("Bu işlemin eski değeri kayıtlı değil; geri alınamaz")
    note = note.strip()
    if not UNDOERS[action.tool_name](s, action.args, action.undo, who, note):
        raise ConflictError("Kayıt bu işlemden sonra değişmiş; geri almak sonraki değişikliği silerdi")
    action.status = ActionStatus.UNDONE
    s.flush()
    audit.record(s, audit.ACTION_UNDONE, "action", action.id, {"status": "EXECUTED"},
                 {"status": "UNDONE", **({"note": note} if note else {}), **audit_args(action)})
    # "Yapıldı" haberini alan uç geri alındığını da duymalı; yoksa kiracının sistemi yanlış bilgiyle kalır.
    announce(s, action, "action.undone", who)
    return action


def audit_args(action: PendingAction) -> dict:
    """Denetim satırı hangi işlem olduğunu kendi söylesin: araç + değerler (kişisel veri maskeli, not metni yok)."""
    return {"tool": action.tool_name,
            "args": Masker().mask_obj({k: v for k, v in action.args.items() if k not in ("body", "note")})}


def announce(s: Session, action: PendingAction, event: str = "action.executed", who: str | None = None) -> None:
    a = action.args
    webhooks.emit(s, event, {
        "action_id": str(action.id), "tool_name": action.tool_name, "args": a, "decided_by": who or action.decided_by,
        **{k: a[k] for k in ("ticket_id", "customer_id") if k in a}}, subscribed="action.executed")


def reject(s: Session, action_id: uuid.UUID, decided_by: str, note: str) -> PendingAction:
    if not note.strip():
        raise ValueError("Ret gerekçesi boş olamaz")  # ajan neden reddedildiğini bilmeli
    action = _decide(s, action_id, ActionStatus.REJECTED, decided_by)
    action.receipt = _receipt(s, action)
    action.decision_note = note.strip()
    s.flush()
    audit.record(s, audit.ACTION_REJECTED, "action", action.id, {"status": "PENDING"},
                 {"status": str(action.status), "note": action.decision_note, **audit_args(action)})
    return action


def cancel_pending(s: Session, run_id: uuid.UUID) -> list[PendingAction]:
    """Vazgeçilen run'ın karar bekleyen önerileri kapanır. Run kilitli olmalı (lock_run). Kimse karar vermediği
    için decided_by boş kalır: onay süresi ölçümüne girmez."""
    pending = list(s.scalars(select(PendingAction).where(
        PendingAction.run_id == run_id, PendingAction.status == ActionStatus.PENDING)
        .order_by(PendingAction.created_at).execution_options(populate_existing=True)))
    for a in pending:
        a.receipt = _receipt(s, a)
        a.status = ActionStatus.CANCELLED
    s.flush()
    return pending


def _receipt(s: Session, action: PendingAction) -> dict | None:
    try:
        return describe(s, action)
    except NotFoundError:  # hedef bu arada silinmiş: karar yine kaydedilir
        return None


def _field_labels(s: Session, ext: dict, args: dict) -> dict[str, str]:
    """Dış işlemin alan adları: "Dekont no (receipt_no)". Açıklamayı karşı sunucu yazar: kısaltılır, tek satıra
    iner ve gerçek ad hep yanında kalır. Açıklama yoksa (ya da sunucu silinmişse) addan türetilir."""
    srv = s.get(McpServer, ext["server_id"])
    tool = next((t for t in (srv.tools if srv else []) if t.get("name") == ext["tool"]), {})
    props = (tool.get("input_schema") or {}).get("properties") or {}
    out = {}
    for k in args:
        desc = props[k].get("description") if isinstance(props.get(k), dict) else None
        label = textwrap.shorten(desc, 40, placeholder="…") if isinstance(desc, str) else ""
        out[k] = f"{label or k.replace('_', ' ').capitalize()} ({k})"
    return out


def describe(s: Session, action: PendingAction, customers: dict | None = None) -> dict:
    """Onay kutusu için: neyi, hangi alanda, eski -> yeni değer. Karardan sonra o anki fiş gösterilir.
    customers: liste sayfası müşterileri toplu okuduysa (customers.with_plans)."""
    if action.receipt is not None:
        return action.receipt
    a = action.args
    if action.tool_name == mail_rules.TOOL:
        return mail_rules.describe(s, action)
    if (ext := action.external) is not None:
        labels = _field_labels(s, ext, a)
        return {"target": f"{ext['server']} ({urlsplit(ext['url']).hostname})", "field": ext["tool"], "old": "",
                "new": "\n".join(f"{labels[k]}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}"
                                 for k, v in a.items())}
    if action.tool_name == "update_ticket_status":
        t = tickets_service.get_plain(s, a["ticket_id"])
        return {"target": f"Talep #{t.id}", "field": "Durum", "old": str(t.status), "new": a["status"]}
    if action.tool_name == "update_ticket_triage":
        t = tickets_service.get_plain(s, a["ticket_id"])
        fields = [f for f in TRIAGE if f in a]
        return {"target": f"Talep #{t.id}", "field": ", ".join(TRIAGE[f] for f in fields),
                "old": ", ".join(str(getattr(t, f)) for f in fields), "new": ", ".join(a[f] for f in fields)}
    if action.tool_name == "add_internal_note":
        t = tickets_service.get_plain(s, a["ticket_id"])
        return {"target": f"Talep #{t.id}", "field": "İç not", "old": "", "new": a["body"]}
    c, plan = (customers or {}).get(a["customer_id"]) or customers_service.get_customer_with_plan(s, a["customer_id"])
    return {"target": f"Müşteri #{c.id} {c.company_name}", "field": "Plan", "old": plan.code,
            "new": a["plan_code"]}
