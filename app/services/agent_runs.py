"""Ajan çalıştırma: run'ı açar, döngüyü çalıştırır, her adımı agent_steps'e yazar.

Döngü (app/agent/loop.py) veritabanını bilmez; adımları döndürür, kaydı burası yapar.
Onay/ret kararından sonra run devam eder: model kararın sonucunu görüp son cevabı yazar.
"""
import json
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.adapters.scenario import RESUME_MARK
from app.agent.masking import MaskedModel, Masker
from app.agent.loop import run_agent
from app.agent.tools import build_tools
from app.models.enums import ActionStatus, RunStatus, StepType
from app.models.tables import AgentRun, AgentStep, PendingAction

log = logging.getLogger("opsagent.agent")

MAX_STEPS = 8

OUTCOME = {
    ActionStatus.EXECUTED: "onaylandı ve uygulandı",
    ActionStatus.REJECTED: "reddedildi, gerekçe: {note}",
    ActionStatus.FAILED: "onaylandı ama uygulanamadı: {note}",
}


def _model_name(model) -> str:
    return getattr(model, "model", None) or type(model).__name__


def _to_step(entry: dict) -> dict:
    """Döngünün log satırı -> agent_steps kolonları (case §13.3 alanları)."""
    if entry["type"] == "tool":
        pending = isinstance(entry["result"], dict) and "pending_action_id" in entry["result"]
        return {"type": StepType.APPROVAL_REQUEST if pending else StepType.TOOL_CALL,
                "tool_name": entry["name"], "input": entry["args"], "output": entry["result"]}
    if entry["type"] == "final":
        return {"type": StepType.FINAL, "output": {"text": entry["text"]}}
    if entry["type"] == "error":
        return {"type": StepType.ERROR, "output": {"error": entry["error"]}}
    return {"type": StepType.ERROR, "output": {"reason": entry["reason"]}}


def _pending_count(s: Session, run_id: uuid.UUID) -> int:
    return s.scalar(select(func.count()).select_from(PendingAction).where(
        PendingAction.run_id == run_id, PendingAction.status == ActionStatus.PENDING))


def _execute(s: Session, run: AgentRun, prompt: str, model, max_steps: int) -> AgentRun:
    first_no = s.scalar(select(func.count()).select_from(AgentStep)
                        .where(AgentStep.run_id == run.id))
    masker = Masker()  # modele ve kayda giden her metin bundan geçer
    try:
        answer, entries = run_agent(prompt, MaskedModel(model, masker), build_tools(s, run.id),
                                    max_steps=max_steps)
        last = entries[-1]
        # Adım sınırı, model hatası ya da boş son cevap (güvenlik filtresi vb.) başarısızlıktır.
        failed = last["type"] in ("stopped", "error") or (last["type"] == "final" and not last["text"])
    except Exception as e:  # noqa: BLE001 — model/ağ hatası run'ı FAILED yapar, uygulamayı çökertmez
        log.exception("run %s: model hatası", run.id)
        answer, failed = None, True
        entries = [{"type": "error", "error": f"{type(e).__name__}: {e}", "latency_ms": None}]

    for i, entry in enumerate(entries):
        cols = masker.mask_obj(_to_step(entry))  # araçlar gerçek değer döndürür; kayda etiket gider
        s.add(AgentStep(run_id=run.id, step_no=first_no + i,
                        latency_ms=entry.get("latency_ms"), **cols))
        # Yapılandırılmış log: her satır JSON, run_id ile aranabilir (case §4.5).
        log.info(json.dumps({"run_id": str(run.id), "step": first_no + i, "type": cols["type"],
                             "tool": cols.get("tool_name"), "latency_ms": entry.get("latency_ms")},
                            ensure_ascii=False))

    run.answer = masker.mask(answer) if answer else answer
    # Bekleyen öneri varsa run hata vermiş olsa bile insan kararını bekler (öneri sahipsiz kalmaz).
    run.status = (RunStatus.WAITING_APPROVAL if _pending_count(s, run.id)
                  else RunStatus.FAILED if failed else RunStatus.DONE)
    run.finished_at = datetime.now(timezone.utc)
    s.flush()
    s.refresh(run)  # steps ilişkisi yeni satırlarla dolsun
    return run


def start_run(s: Session, question: str, model, max_steps: int = MAX_STEPS) -> AgentRun:
    # Soru kayda maskeli yazılır; modele giderken MaskedModel ayrıca maskeler.
    run = AgentRun(question=Masker().mask(question), model=_model_name(model))
    s.add(run)
    s.flush()  # run.id lazım (araçlar bekleyen işlemi bu run'a bağlayacak)
    return _execute(s, run, question, model, max_steps)  # ham soru: etiketleri bu run'ın masker'ı verir


def get_run(s: Session, run_id: uuid.UUID) -> AgentRun | None:
    return s.get(AgentRun, run_id)


def recent_runs(s: Session, limit: int = 20) -> list[AgentRun]:
    return list(s.scalars(select(AgentRun).order_by(AgentRun.created_at.desc()).limit(limit)))


def continue_after_decision(s: Session, run_id: uuid.UUID, model,
                            max_steps: int = MAX_STEPS) -> AgentRun | None:
    """Run'ın bekleyen işlemlerinin hepsi karara bağlandıysa ajan kaldığı yerden devam eder."""
    run = s.get(AgentRun, run_id)
    if run is None or run.status != RunStatus.WAITING_APPROVAL or _pending_count(s, run_id):
        return run
    decided = s.scalars(select(PendingAction).where(PendingAction.run_id == run_id)
                        .order_by(PendingAction.created_at)).all()
    lines = [f"- {a.tool_name} {json.dumps(a.args, ensure_ascii=False)}: "
             + OUTCOME.get(a.status, str(a.status)).format(note=a.decision_note)
             for a in decided]
    # shortcut: önceki konuşma yerine özet (soru + önceki cevap + kararlar) gönderiliyor;
    # sağlayıcıya özel ham mesajlar (Gemini thought signature) DB'de saklanmıyor.
    prompt = (f"{run.question}\n\nÖnceki cevabın: {run.answer}\n\n{RESUME_MARK}\n"
              + "\n".join(lines)
              + "\n\nBu sonuçlara göre kullanıcıya son durumu kısaca bildir.")
    return _execute(s, run, prompt, model, max_steps)
