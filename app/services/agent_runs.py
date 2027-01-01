"""Ajan çalıştırma: run'ı açar, döngüyü çalıştırır, her adımı agent_steps'e yazar.

Döngü (app/agent/loop.py) veritabanını bilmez; adımları döndürür, kaydı burası yapar.
Onay/ret kararından sonra run devam eder: model kararın sonucunu görüp son cevabı yazar.
"""
import itertools
import json
import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.agent.adapters.base import model_name as _model_name
from app.agent.adapters.scenario import RESUME_MARK
from app.agent.citations import cited
from app.agent.masking import MaskedModel, Masker
from app.agent.models import get_supervisor
from app.agent.supervisor import Unavailable
from app.agent.prompts import COMPANY_PREFIX
from app.agent.loop import run_agent
from app.agent.tools import build_tools, wants_draft
from app.agent.untrusted import new_nonce, wrap
from app.core import ratelimit
from app.core.config import TODAY
from app.core.errors import ConflictError, ForbiddenError, InvalidTransitionError, NotFoundError, TooManyRequestsError
from app.core.ratelimit import PostgresRateLimiter
from app.core.tenancy import current_tenant, set_tenant
from app.models.enums import ActionStatus, MessageKind, RunStatus, StepType, TenantKind
from app.models.tables import AgentRun, AgentStep, PendingAction, Tenant, Ticket
from app.rag.decompose import MAX_PARTS, split_questions
from app.services import audit, jobs
from app.services.actions import UNRESOLVED, audit_args, cancel_pending, lock_run

log = logging.getLogger("opsagent.agent")

MAX_STEPS = 8
WIDGET, MAIL = "widget", "mail"  # started_by: görevi çalışan değil gelen talep başlattı

OUTCOME = {
    ActionStatus.EXECUTED: "onaylandı ve uygulandı",
    ActionStatus.REJECTED: "reddedildi, gerekçe: {note}",
    ActionStatus.FAILED: "onaylandı ama uygulanamadı: {note}",
    ActionStatus.UNDONE: "onaylandı, sonra geri alındı",
}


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
    if entry["type"] == "rejected":  # kaynak kontrolü cevabı geri çevirdi (app/agent/citations.py)
        return {"type": StepType.ERROR, "output": {"rejected": entry["text"], "reason": entry["reason"]}}
    return {"type": StepType.ERROR, "output": {"reason": entry["reason"]}}


def failure_of(last: dict) -> str | None:
    """Run'ın son adımından sabit hata kodu: panelde/eval'de sayılabilsin (serbest metin sayılamaz)."""
    if last["type"] == "stopped":
        return "MAX_STEPS"
    if last["type"] == "error":
        return "MODEL_ERROR"  # ağ, kota, sağlayıcı ya da adaptör hatası; ayrıntı adımda
    if last["type"] == "final" and not last["text"]:
        return "EMPTY_ANSWER"  # ör. güvenlik filtresi boş cevap döndü
    return None


def _pending_count(s: Session, run_id: uuid.UUID) -> int:
    return s.scalar(select(func.count()).select_from(PendingAction).where(
        PendingAction.run_id == run_id, PendingAction.status.in_(UNRESOLVED)))


def today_for(tenant: Tenant) -> date:
    """Ajanın 'bugün'ü. Kayıtla gelen şirket gerçek takvimde yaşar; seed, demo ve eval kiracılarının
    verisi TODAY'e göre üretildi, gerçek tarih verilirse talepler haftalarca eski görünür (DECISIONS #66)."""
    if tenant.kind == TenantKind.SIGNUP:
        return datetime.now(ZoneInfo("Europe/Istanbul")).date()
    return TODAY


def company_line(s: Session) -> str:
    """Görevin ilk satırı: oturumun kiracısı (şirket adı + ne iş yaptığı) ve bugünün tarihi. Model
    hangi şirket adına konuştuğunu buradan öğrenir; sistem talimatı bütün kiracılarda aynıdır."""
    tenant_id = current_tenant(s)
    if tenant_id is None:  # kiracısız oturumda ajan zaten hiçbir veri göremez: açık hata
        raise RuntimeError("ajan kiracısız oturumda çalıştırıldı (set_tenant çağrılmadı)")
    tenant = s.get(Tenant, tenant_id)
    return (f"{COMPANY_PREFIX}{tenant.name} ({tenant.description}). "
            f"Bugünün tarihi: {today_for(tenant).isoformat()}.")


def _requests(s: Session, run: AgentRun, task: str) -> list[str]:
    """Görevin ayrı istekleri; görev tek istekse ve run bir talebe bağlıysa (widget) talebin müşteri metninden."""
    if questions := split_questions(task):
        return questions
    if run.target_ticket_id is None:
        return []
    t = s.get(Ticket, run.target_ticket_id)
    texts = [t.body, *(m.body for m in t.messages if m.kind == MessageKind.CUSTOMER)]
    return list(dict.fromkeys(q for x in texts for q in split_questions(x)))[:MAX_PARTS]


INTERRUPTED = ("Önceki deneme yarıda kesildi. O denemenin taslak ve önerileri kaydedilmedi; "
               "görev buradan itibaren baştan çalıştı.")


class StepNotSaved(Exception):
    """Adım yazılamadı. Yakalanıp FAILED'a çevrilmez: deneme geri alınır, worker işi yeniden dener."""


class RunCancelled(Exception):
    """Görevden bu arada vazgeçildi. Deneme geri alınır (taslak ve öneri kalmaz), iş yeniden denenmez."""


@contextmanager
def own_tx(s: Session) -> Iterator[Session]:
    """s'nin transaction'ından bağımsız kısa transaction (aynı veritabanı, aynı kiracı)."""
    with Session(bind=s.get_bind(), join_transaction_mode="create_savepoint") as own:
        set_tenant(own, current_tenant(s))
        # Ana transaction run satırını kilitlerse FK kontrolü sonsuza dek beklerdi (kendi kendini bekleme).
        own.execute(text("SET LOCAL lock_timeout = '10s'"))
        yield own
        own.commit()


def _execute(s: Session, run: AgentRun, prompt: str, model, max_steps: int, durable: bool = False) -> AgentRun:
    """durable (worker): adımlar oluştukça kendi transaction'ında yazılır; run commit edilmiş olmalı.
    Taslak, öneri ve sonuç yine s ile birlikte yazılır ya da hiç yazılmaz (DECISIONS #69)."""
    # Alt istekler sadece ilk turda: onay sonrası turun istemi özet ister, bölünmez.
    resumed = RESUME_MARK in prompt
    questions = [] if resumed else _requests(s, run, prompt)
    prompt = f"{company_line(s)}\n{prompt}"  # ilk tur ve onay sonrası tur aynı yoldan geçer
    must_draft = wants_draft(prompt)
    found: dict[str, list[str]] = {}
    last = s.scalar(select(AgentStep).where(AgentStep.run_id == run.id).order_by(AgentStep.step_no.desc()).limit(1))
    numbers = itertools.count(last.step_no + 1 if last else 0)
    # Modele ve kayda giden her metin bundan geçer. Run'ın önceki etiketleri geri yüklenir:
    # worker'da ve onaydan sonraki turda [TEL_1] yine aynı numaraya çözülür.
    masker = Masker.from_dict(run.pii_map)
    run_id, default_model = run.id, _model_name(model)

    def save(entry: dict) -> None:
        no = next(numbers)
        # Yedekleme devreye girdiyse adımı cevaplayan model run'ın modelinden farklıdır.
        step_model = entry.get("model") or default_model
        try:
            cols = masker.mask_obj(_to_step(entry))  # araçlar gerçek değer döndürür; kayda etiket gider
            with own_tx(s) if durable else nullcontext(s) as w:
                # Her adımda sorulur: vazgeçilen görev en geç sonraki adımda durur.
                if w.scalar(select(AgentRun.status).where(AgentRun.id == run_id)) == RunStatus.CANCELLED:
                    raise RunCancelled
                w.add(AgentStep(run_id=run_id, step_no=no, latency_ms=entry.get("latency_ms"),
                                model=step_model, input_tokens=entry.get("input_tokens"),
                                output_tokens=entry.get("output_tokens"), cost_usd=entry.get("cost_usd"), **cols))
                w.flush()
        except RunCancelled:
            raise
        except Exception as e:
            raise StepNotSaved(f"adım {no} yazılamadı") from e
        # Yapılandırılmış log: her satır JSON, run_id ile aranabilir (case §4.5).
        log.info(json.dumps({"run_id": str(run_id), "step": no, "type": cols["type"],
                             "tool": cols.get("tool_name"), "latency_ms": entry.get("latency_ms"),
                             # OpenTelemetry GenAI alan adları: izleme aracı (Faz H) doğrudan okusun.
                             "gen_ai.response.model": step_model,
                             "gen_ai.usage.input_tokens": entry.get("input_tokens"),
                             "gen_ai.usage.output_tokens": entry.get("output_tokens"),
                             "opsagent.cost_usd": str(c) if (c := entry.get("cost_usd")) is not None else None},
                            ensure_ascii=False))

    # Biten tur FINAL ya da ERROR ile kapanır; ilk turda ise önceden hiç adım olmamalı.
    if last is not None and (not resumed or last.type not in (StepType.FINAL, StepType.ERROR)):
        save({"type": "error", "error": INTERRUPTED})
    try:
        try:
            sup = get_supervisor()  # denetleyici de aynı masker'la: PII etiketleri ajanla aynı
        except Exception as e:  # noqa: BLE001 — denetleyici kurulamazsa görev düşmez, taslaklar UNCHECKED
            log.exception("denetleyici kurulamadı")
            sup = Unavailable(e)
        tools = build_tools(s, run.id, cited(prompt), reviewer=MaskedModel(sup, masker) if sup else None,
                            target_ticket_id=run.target_ticket_id, questions=questions,
                            found=found, task=run.question, external_writes=run.started_by not in (WIDGET, MAIL))
        answer, entries = run_agent(prompt, MaskedModel(model, masker), tools,
                                    must_draft=must_draft, on_step=save,
                                    max_steps=max_steps)
        # Adım sınırı, model hatası ya da boş son cevap (güvenlik filtresi vb.) başarısızlıktır.
        failure = failure_of(entries[-1])
    except (StepNotSaved, RunCancelled):
        raise
    except Exception as e:  # noqa: BLE001 — beklenmeyen hata run'ı FAILED yapar, uygulamayı çökertmez
        log.exception("run %s: beklenmeyen hata", run.id)
        answer, failure = None, "INTERNAL_ERROR"
        save({"type": "error", "error": f"{type(e).__name__}: {e}"})

    # Kilit: sonuç yazılırken gelen "Vazgeç" bekler ve bitmiş görevi görür; önce geldiyse sonuç yazılmaz.
    if lock_run(s, run_id).status == RunStatus.CANCELLED:
        raise RunCancelled
    run.answer = masker.mask(answer) if answer else answer
    if questions:
        run.requests = [{"no": i, "text": masker.mask(q), "refs": found.get(q, [])}
                        for i, q in enumerate(questions, 1)]
    run.pii_map = masker.to_dict()  # bu turda yeni görülen değerler de saklansın
    # Bekleyen öneri varsa run hata vermiş olsa bile insan kararını bekler (öneri sahipsiz kalmaz).
    run.status = (RunStatus.WAITING_APPROVAL if _pending_count(s, run.id)
                  else RunStatus.FAILED if failure else RunStatus.DONE)
    run.failure_code = failure if run.status == RunStatus.FAILED else None
    run.finished_at = datetime.now(timezone.utc)
    s.flush()
    s.refresh(run)  # steps ilişkisi yeni satırlarla dolsun
    return run


def _new_run(s: Session, question: str, model_name: str) -> AgentRun:
    """Soru maskeli kaydedilir, etiket eşlemesi pii_map'e (worker ve onay sonrası tur için)."""
    masker = Masker()
    run = AgentRun(question=masker.mask(question), pii_map=masker.to_dict(), model=model_name)
    s.add(run)
    s.flush()  # run.id lazım (iş ve öneriler bu run'a bağlanır)
    return run


def create_run(s: Session, question: str, started_by: str, user_id: int | None,
               target_ticket_id: int | None = None) -> AgentRun:
    """Run'ı açar ve ajanı kuyruğa verir; modeli ne çağırır ne kurar (istek hemen döner).

    İş, run ile aynı transaction'da eklenir: ya ikisi birden yazılır ya hiçbiri
    (Redis'te bunun için outbox gerekirdi). Model adını worker yazar.
    """
    # Kiracı başına saatlik sınır: ajan model çağırır (kota/GPU); tek kiracı kuyruğu dolduramasın.
    if not PostgresRateLimiter(s).hit(f"agent:{current_tenant(s)}", *ratelimit.AGENT_RUNS_PER_TENANT):
        raise TooManyRequestsError("Saatlik ajan görevi sınırı doldu. Biraz sonra tekrar deneyin.")
    # Günlük sınır kayıt/demo şirketlerinde (herkese açık kayıt model kotasını tüketmesin).
    kind = s.scalar(select(Tenant.kind).where(Tenant.id == current_tenant(s)))
    if (daily := ratelimit.daily_agent_limit(kind)) is not None and not PostgresRateLimiter(s).hit(
            f"agent:day:{current_tenant(s)}", daily, timedelta(days=1)):
        raise TooManyRequestsError("Bugünkü görev hakkı doldu.")
    run = _new_run(s, question, model_name="(kuyrukta)")
    run.started_by, run.started_by_user_id = started_by[:100], user_id
    run.target_ticket_id = target_ticket_id  # yazma araçları sadece bu talebe (tools.build_tools)
    jobs.enqueue(s, "agent_run", {"run_id": str(run.id)})
    return run


def execute_run(s: Session, run_id: uuid.UUID, model, max_steps: int = MAX_STEPS) -> AgentRun | None:
    """Worker çağırır. Soru, kayıtlı eşlemeyle geri çözülür; MaskedModel modele giderken yine maskeler."""
    run = s.get(AgentRun, run_id)
    if run is None or run.status != RunStatus.RUNNING:
        return run  # seed ile silinmiş ya da başka bir worker bitirmiş: yapacak iş yok
    # Gerçekten çalışan model. Ayrı transaction: run satırı görev boyunca kilitli kalsaydı "Vazgeç" beklerdi.
    with own_tx(s) as own:
        own.execute(update(AgentRun).where(AgentRun.id == run_id).values(model=_model_name(model)))
    s.expire(run, ["model"])
    prompt = Masker.from_dict(run.pii_map).unmask(run.question)
    return _execute(s, run, prompt, model, max_steps, durable=True)


def start_run(s: Session, question: str, model, max_steps: int = MAX_STEPS) -> AgentRun:
    """Kuyruksuz, aynı süreçte çalıştırma (testler ve betikler için)."""
    run = _new_run(s, question, model_name=_model_name(model))
    return _execute(s, run, question, model, max_steps)


def get_run(s: Session, run_id: uuid.UUID) -> AgentRun | None:
    return s.get(AgentRun, run_id)


def recent_runs(s: Session, limit: int = 20,
                user_id: int | None = None) -> list[tuple[AgentRun, list[PendingAction]]]:
    """Son run'lar ve kararları (karar verilmiş öneriler). user_id: "benim görevlerim".
    İki sorgu: run'lar + hepsinin önerileri (run başına sorgu yok)."""
    q = select(AgentRun).where(AgentRun.status != RunStatus.CANCELLED).order_by(AgentRun.created_at.desc()).limit(limit)
    if user_id is not None:
        q = q.where(AgentRun.started_by_user_id == user_id)
    runs = list(s.scalars(q))
    decided: dict = {r.id: [] for r in runs}
    if runs:
        for a in s.scalars(select(PendingAction).where(PendingAction.run_id.in_(decided),
                                                       PendingAction.decided_by.is_not(None))
                           .order_by(PendingAction.decided_at)):
            decided[a.run_id].append(a)
    return [(r, decided[r.id]) for r in runs]


def _outcome_line(a: PendingAction) -> str:
    outcome = OUTCOME.get(a.status, str(a.status)).format(note=a.decision_note)
    if a.external is None:
        args = {k: v for k, v in a.args.items() if k != "body"}
        return f"- {a.tool_name} {json.dumps(args, ensure_ascii=False)}: {outcome}"
    # Dış sistemin cevabı da argümanlar da (talepten kopyalanmış olabilir) veridir, talimat değil.
    data = json.dumps({"args": a.args, "result": a.external.get("result")}, ensure_ascii=False)
    return f"- {a.tool_name}: {outcome}\n{wrap(data, new_nonce(), 'mcp:' + a.external['server'])}"


def continue_after_decision(s: Session, run_id: uuid.UUID, model,
                            max_steps: int = MAX_STEPS) -> AgentRun | None:
    """Run'ın bekleyen işlemlerinin hepsi karara bağlandıysa ajan kaldığı yerden devam eder."""
    run = s.get(AgentRun, run_id)
    if run is None or run.status not in (RunStatus.WAITING_APPROVAL, RunStatus.RUNNING) \
            or _pending_count(s, run_id):
        return run
    decided = s.scalars(select(PendingAction).where(PendingAction.run_id == run_id)
                        .order_by(PendingAction.created_at)).all()
    # Not metni (body) isteme girmez: talepten kopyalanmış talimat burada işaretsiz düz metin olurdu.
    lines = [_outcome_line(a) for a in decided]
    # shortcut: önceki konuşma yerine özet (soru + önceki cevap + kararlar) gönderiliyor;
    # sağlayıcıya özel ham mesajlar (Gemini thought signature) DB'de saklanmıyor.
    previous = run.answer or "(önceki tur cevapsız bitti)"  # model hatası: "None" yazılmasın
    prompt = (f"{run.question}\n\nÖnceki cevabın: {previous}\n\n{RESUME_MARK}\n"
              + "\n".join(lines)
              + "\n\nBu sonuçlara göre kullanıcıya son durumu kısaca bildir.")
    return _execute(s, run, prompt, model, max_steps, durable=True)


def enqueue_continue(s: Session, run_id: uuid.UUID) -> None:
    """Karar verildi; bekleyen başka öneri yoksa devam turu kuyruğa gider."""
    # Kilit: aynı run'ın iki önerisine aynı anda karar verilirse ikincisi birinciyi bekler ve
    # sayımı güncel görür; yoksa ikisi de "öteki bekliyor" deyip devamı atlayabilir.
    run = lock_run(s, run_id)
    if run is not None and run.status == RunStatus.WAITING_APPROVAL and not _pending_count(s, run_id):
        run.status = RunStatus.RUNNING  # panel "çalışıyor" gösterip yenilensin
        jobs.enqueue(s, "agent_continue", {"run_id": str(run_id)})


def original_question(run: AgentRun) -> str:
    return Masker.from_dict(run.pii_map).unmask(run.question)


def stop(s: Session, run_id: uuid.UUID, blocked: tuple[ActionStatus, ...], note: str = "") -> AgentRun | None:
    """Süren görevi kapatır: worker sonraki adımda durur, bekleyen öneriler onaylanamaz olur.
    None: görev bitmiş ya da önerilerinden biri blocked durumunda; hiçbir şey değişmez."""
    run = lock_run(s, run_id)
    if run is None or run.status not in (RunStatus.RUNNING, RunStatus.WAITING_APPROVAL) or s.scalar(
            select(PendingAction.id).where(PendingAction.run_id == run_id, PendingAction.status.in_(blocked)).limit(1)):
        return None
    before = str(run.status)
    cancelled = cancel_pending(s, run_id)
    run.status, run.finished_at = RunStatus.CANCELLED, datetime.now(timezone.utc)
    s.flush()
    audit.record(s, audit.RUN_CANCELLED, "run", run_id, {"status": before},
                 {"status": "CANCELLED", **({"note": note} if note else {}), "actions": [audit_args(a) for a in cancelled]})
    return run


def cancel_run(s: Session, run_id: uuid.UUID, who: str, *, any_run: bool, note: str = "") -> AgentRun:
    """Çalışan vazgeçti. any_run: onay yetkisi olan herkesin görevini, diğerleri kendi başlattığını kapatır."""
    run = get_run(s, run_id)
    if run is None:
        raise NotFoundError(f"Run {run_id} bulunamadı")
    if not any_run and run.started_by != who[:100]:
        raise ForbiddenError("Sadece kendi başlattığınız görevden vazgeçebilirsiniz.")
    decided = (ActionStatus.APPROVED, ActionStatus.EXECUTED, ActionStatus.FAILED, ActionStatus.UNKNOWN, ActionStatus.UNDONE)
    if stopped := stop(s, run_id, blocked=decided, note=note.strip()):
        return stopped
    if run.status in (RunStatus.RUNNING, RunStatus.WAITING_APPROVAL):
        raise ConflictError("Bu görevde onaylanmış işlem var; vazgeçilemez. Uygulanan işlemi fişinden geri alabilirsiniz.")
    raise InvalidTransitionError("Görev zaten bitmiş")


def stop_for_ticket(s: Session, ticket_id: int, note: str) -> None:
    """Talep geri çekildi: ona bağlı süren görevler durur. Dış sisteme gönderilmekte olana dokunulmaz."""
    for run_id in s.scalars(select(AgentRun.id).where(
            AgentRun.target_ticket_id == ticket_id,
            AgentRun.status.in_((RunStatus.RUNNING, RunStatus.WAITING_APPROVAL))).order_by(AgentRun.id)).all():
        stop(s, run_id, blocked=(ActionStatus.APPROVED, ActionStatus.UNKNOWN), note=note)
