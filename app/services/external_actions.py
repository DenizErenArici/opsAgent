"""Onaylı dış yazma (Aşama 11): onaylanan işlemi worker en çok bir kez gönderir: kiracının MCP sunucusuna
ya da iletilen maili e-posta sunucusuna (mail_rules.sender).

Kural: istek gitmiş olabilir ama cevap yoksa kendiliğinden tekrar yok (çift iade olmasın); işlem UNKNOWN olur,
insan karşı sisteme bakıp resolve() ile sonuçlandırır. Anahtar her denemede aynı: işlemin kimliği.
"""
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import jsonschema
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.agent import mcp_client
from app.agent.tools.external import ExternalTool, external_tools
from app.core.errors import InvalidTransitionError, NotFoundError
from app.models.enums import ACTION_TRANSITIONS, ActionStatus, can_transition
from app.models.tables import PendingAction
from app.services import actions, agent_runs, audit, jobs, mail_rules

RETRY = [5, 30]  # sn; sadece istek hiç gitmediyse
INTERRUPTED = "Gönderim yarıda kesildi; işlemin karşı sistemde yapılıp yapılmadığı bilinmiyor."


def _target(s: Session, a: PendingAction) -> ExternalTool | None:
    """Onaylanan bağlantı ve araç hâlâ aynı mı; değilse None (başka yere gönderilmez)."""
    ext = external_tools(s).get(a.tool_name)
    if ext is None or ext.server_id != a.external["server_id"] or ext.endpoint.url != a.external["url"]:
        return None
    return ext if jsonschema.Draft202012Validator(ext.schema).is_valid(a.args) else None


def _sender(s: Session, a: PendingAction) -> Callable[[], tuple[str, str]] | None:
    if a.tool_name == mail_rules.TOOL:
        return mail_rules.sender(s, a)
    ext = _target(s, a)
    return ext and (lambda: mcp_client.send_write(ext.endpoint, ext.tool, a.args, key=str(a.id)))


def _locked(s: Session, action_id: uuid.UUID) -> PendingAction | None:
    # Önce run (actions.lock_run'daki sıra): _close sonunda run'ı da kilitler; ters sıra "Vazgeç" ile kilitlenirdi.
    actions.lock_run(s, s.scalar(select(PendingAction.run_id).where(PendingAction.id == action_id)))
    return s.scalar(select(PendingAction).where(PendingAction.id == action_id).with_for_update()
                    .execution_options(populate_existing=True))


def _close(s: Session, a: PendingAction, status: ActionStatus, note: str | None, result: str | None = None) -> None:
    """Sonucu yazar; kesinse ajan devam eder, belirsizse run insanı bekler."""
    before = a.status
    if not can_transition(ACTION_TRANSITIONS, before, status):
        raise InvalidTransitionError(f"İşlem {before} durumunda")
    a.status, a.decision_note = status, note
    if result is not None:
        a.external = {**a.external, "result": result}
    s.flush()
    audit.record(s, audit.ACTION_EXTERNAL, "action", a.id, {"status": str(before)}, 
                 {"status": str(status), **({"note": note} if note else {}), **actions.audit_args(a)})
    if status == ActionStatus.EXECUTED:
        actions.announce(s, a)
    if status != ActionStatus.UNKNOWN:
        agent_runs.enqueue_continue(s, a.run_id)


def execute(s: Session, payload: dict) -> None:
    """Worker işleyicisi: bir gönderim. Ağ hatası fırlatmaz; yeniden denemeyi kendisi kuyruğa koyar."""
    a = s.get(PendingAction, uuid.UUID(payload["action_id"]))
    if a is None or a.status != ActionStatus.APPROVED:
        return
    if a.sent_at is not None:  # önceki deneme gönderirken öldü
        _close(s, _locked(s, a.id), ActionStatus.UNKNOWN, INTERRUPTED)
        return
    send = _sender(s, a)
    if send is None:
        _close(s, _locked(s, a.id), ActionStatus.FAILED, "Hedef (bağlantı, araç ya da iletme kuralı) onaydan sonra değişmiş; istek gönderilmedi.")
        return
    # Ayrı transaction: işaret, çağrıdan önce kalıcı olmalı; yoksa ölen worker'ın izi kalmaz.
    with agent_runs.own_tx(s) as own:
        claimed = own.execute(update(PendingAction).where(
            PendingAction.id == a.id, PendingAction.status == ActionStatus.APPROVED, PendingAction.sent_at.is_(None))
            .values(sent_at=datetime.now(timezone.utc))).rowcount
    if not claimed:
        return
    outcome, text = send()
    a = _locked(s, a.id)
    if outcome == "done":
        _close(s, a, ActionStatus.EXECUTED, None, text)
    elif outcome == "refused":
        _close(s, a, ActionStatus.FAILED, "Dış sistem işlemi reddetti.", text)
    elif outcome == "unknown":
        _close(s, a, ActionStatus.UNKNOWN, f"İstek gitti ama cevap alınamadı ({text}).")
    else:
        a.sent_at = None
        tries = payload.get("tries", 0)
        if tries < len(RETRY):
            jobs.enqueue(s, "external_action", {"action_id": str(a.id), "tries": tries + 1},
                         run_after=datetime.now(timezone.utc) + timedelta(seconds=RETRY[tries]))
        else:
            _close(s, a, ActionStatus.FAILED, f"Dış sisteme ulaşılamadı ({text}); istek gönderilmedi.")


def give_up(s: Session, payload: dict, error: str | None) -> None:
    """Kuyruk işi bıraktı (worker çağırır): işlem "gönderiliyor"da asılı kalmasın."""
    a = _locked(s, uuid.UUID(payload["action_id"]))
    if a is None or a.status != ActionStatus.APPROVED:
        return
    if a.sent_at is not None:
        _close(s, a, ActionStatus.UNKNOWN, INTERRUPTED)
    else:
        _close(s, a, ActionStatus.FAILED, f"Arka plan işi başarısız ({error}); istek gönderilmedi.")


def resolve(s: Session, action_id: uuid.UUID, outcome: str, who: str) -> PendingAction:
    """İnsan karşı sisteme baktı. outcome: done | not_done | retry (aynı anahtarla yeniden gönder)."""
    a = _locked(s, action_id)
    if a is None:
        raise NotFoundError(f"Bekleyen işlem {action_id} bulunamadı")
    if a.status != ActionStatus.UNKNOWN:
        raise InvalidTransitionError("Sadece sonucu belirsiz işlem sonuçlandırılır")
    a.decided_by, a.decided_at = who[:100], datetime.now(timezone.utc)
    if outcome == "retry":
        a.sent_at = None
        a.status, a.decision_note = ActionStatus.APPROVED, None
        s.flush()
        audit.record(s, audit.ACTION_EXTERNAL, "action", a.id, {"status": "UNKNOWN"}, 
                     {"status": "APPROVED", "note": "retry", **actions.audit_args(a)})
        jobs.enqueue(s, "external_action", {"action_id": str(a.id)})
    elif outcome == "done":
        _close(s, a, ActionStatus.EXECUTED, "Karşı sistemden elle doğrulandı.")
    else:
        _close(s, a, ActionStatus.FAILED, "Karşı sistemde yapılmadığı elle doğrulandı.")
    return a
