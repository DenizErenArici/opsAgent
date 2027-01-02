"""Arka plan worker'ı: python -m app.worker

Kuyruktaki işleri tek tek alır. Birden fazla worker aynı anda çalışabilir (SKIP LOCKED).
Her iş üç ayrı transaction: al (commit, diğerleri RUNNING görsün) → çalıştır → sonucu yaz.
"""
import argparse
import logging
import os
import threading
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.agent.adapters.base import model_name
from app.agent.models import get_model
from app.core import config, ratelimit
from app.core.db import SessionLocal
from app.core.tenancy import set_tenant
from app.models.enums import JobStatus, RunStatus
from app.models.tables import Article, Job
from app.services import (actions, agent_runs, audit, crawler, docs, external_actions, jobs, severity, tenant_fns,
                          webhooks)

logger = logging.getLogger("opsagent.worker")

def _agent_run(s: Session, p: dict) -> None:
    agent_runs.execute_run(s, uuid.UUID(p["run_id"]), get_model())


def _agent_continue(s: Session, p: dict) -> None:
    agent_runs.continue_after_decision(s, uuid.UUID(p["run_id"]), get_model())


def _reindex_article(s: Session, p: dict) -> None:
    article = s.get(Article, p["article_id"])
    if article is not None:  # makale bu arada silinmiş olabilir
        docs.reindex_article(s, article)


# İş türü -> işleyici(session, payload)
HANDLERS: dict[str, Callable[[Session, dict], None]] = {
    "agent_run": _agent_run,
    "agent_continue": _agent_continue,
    "reindex_article": _reindex_article,
    "webhook": webhooks.deliver,  # hata fırlatmaz, kendi takvimiyle yeniden kuyruğa koyar
    "external_action": external_actions.execute,  # ağ hatası fırlatmaz; en çok bir kez gönderir (Aşama 11)
    "severity": severity.rate_ticket,  # yeni talebin önceliği; model kapalıysa hiçbir şey yapmaz
    "crawl": crawler.crawl,  # sayfa hatalarını kendisi yazar; bitince sonraki taramayı kuyruğa koyar
}

POLL_SECONDS = 1.0


def _fail_run(s: Session, payload: dict, error: str | None) -> None:
    """Ajan işi denemelerini bitirdiyse run "çalışıyor"da takılı kalmasın."""
    if "action_id" in payload:
        external_actions.give_up(s, payload, error)
    if "source_id" in payload:
        crawler.give_up(s, payload, error)
    if "run_id" not in payload:
        return
    run = actions.lock_run(s, uuid.UUID(payload["run_id"]))  # bu arada vazgeçildiyse üstüne yazılmasın
    if run is not None and run.status == RunStatus.RUNNING:
        run.status, run.answer = RunStatus.FAILED, f"Arka plan işi başarısız: {error}"
        run.failure_code = "WORKER_FAILED"


def _heartbeat(job_id: int, stop: threading.Event) -> None:
    """İş sürerken locked_at'i düzenli günceller: uzun run "worker öldü" sanılıp ikinci kez
    başlatılmasın. Kendi kısa transaction'ı: işin transaction'ı bitene kadar beklemez."""
    while not stop.wait(jobs.HEARTBEAT.total_seconds()):
        try:
            with SessionLocal.begin() as s:
                jobs.beat(s, job_id)
        except Exception:  # noqa: BLE001 — kaçan tek vuruş işi durdurmaz; sürerse iş bayat sayılır
            logger.warning("iş %s: heartbeat yazılamadı", job_id, exc_info=True)


def run_once(scope: Callable[[], AbstractContextManager[Session]] = SessionLocal.begin) -> bool:
    """Bir iş işler. İş yoksa False. scope: transaction açan context manager (testte değişir).

    Kiracı: kuyruk platform tablosu (RLS yok), iş kiracısız alınır. Sonra her transaction işin
    kendi kiracısına geçer; bir önceki işin kiracısı asla taşınmaz."""
    with scope() as s:
        job = jobs.claim(s, list(HANDLERS))
        if job is None:
            return False
        job_id, kind, payload, attempt, tenant_id = (job.id, job.kind, dict(job.payload),
                                                     job.attempts, job.tenant_id)
        if job.status == JobStatus.FAILED:  # denemesi bitmiş bayat iş (worker defalarca öldü)
            set_tenant(s, tenant_id)
            _fail_run(s, payload, job.error)
            return True

    error = None
    stop = threading.Event()
    beater = threading.Thread(target=_heartbeat, args=(job_id, stop), daemon=True,
                              name=f"heartbeat-{job_id}")
    beater.start()
    try:
        with scope() as s:
            set_tenant(s, tenant_id)
            audit.set_actor(s, "OpsAgent")  # ajanın yazdıkları (taslak) kayda ajan adıyla girer
            HANDLERS[kind](s, payload)
    except agent_runs.RunCancelled:
        logger.info("iş %s: görevden vazgeçildi, durduruldu", job_id)
    except Exception as e:  # noqa: BLE001 — iş hatası worker'ı düşürmez; kayda geçer, yeniden denenir
        logger.exception("iş %s (%s) hata verdi", job_id, kind)
        error = f"{type(e).__name__}: {e}"
    finally:
        stop.set()
        beater.join(timeout=5)

    with scope() as s:
        job = s.get(Job, job_id, with_for_update=True)
        if job is None:  # iş sürerken silindi (süresi dolan demo şirketi): yazılacak sonuç yok
            return True
        if job.status != JobStatus.RUNNING or job.attempts != attempt:
            # Bu deneme MAX_RUNTIME'ı aştı, iş başka worker'a geçti (ya da kapandı): sonucu artık bizim değil.
            logger.warning("iş %s: geç döndü (deneme %d, şimdiki %d); sonuç yazılmadı",
                           job_id, attempt, job.attempts)
            return True
        jobs.finish(s, job, error)
        if job.status == JobStatus.FAILED:
            set_tenant(s, tenant_id)
            _fail_run(s, payload, error)
    return True


HOUSEKEEPING_EVERY = timedelta(hours=1)
_last_housekeeping: datetime | None = None
_housekeeping_lock = threading.Lock()


def housekeeping_due(now: datetime) -> bool:
    """Süreç içinde en fazla saatte bir. Birden çok worker süreci de çalıştırsa DELETE zararsız."""
    global _last_housekeeping
    with _housekeeping_lock:
        if _last_housekeeping is not None and now - _last_housekeeping < HOUSEKEEPING_EVERY:
            return False
        _last_housekeeping = now
        return True


def housekeeping(s: Session, now: datetime) -> int:
    """Platform tablolarının temizliği: süresi çoktan dolmuş hız sınırı sayaçları (dönüş: silinen satır),
    süresi dolan demo şirketleri (Aşama 6a) ve eski kod/oturum/bitmiş iş satırları (sayıları log'a)."""
    demos = tenant_fns.call_rows(s, "purge_demo_tenants", p_ttl=config.DEMO_TTL)[0][0]
    if demos:
        logger.info("temizlik: %d demo şirketi silindi", demos)
    if rows := tenant_fns.call_rows(s, "purge_expired_rows")[0][0]:
        logger.info("temizlik: %d eski kod/oturum/iş satırı silindi", rows)
    return ratelimit.purge_expired(s, timedelta(days=1))


def _maybe_housekeeping() -> None:
    now = datetime.now(timezone.utc)
    if housekeeping_due(now):
        try:
            with SessionLocal.begin() as s:
                logger.info("temizlik: %d hız sınırı satırı silindi", housekeeping(s, now))
        except Exception:  # noqa: BLE001 — temizlik hatası iş işlemeyi durdurmaz
            logger.exception("temizlik hata verdi")


def serve(concurrency: int, stop: threading.Event) -> list[threading.Thread]:
    """concurrency iş parçacığı, her biri kendi run_once döngüsünde. stop gelince elindeki işi
    bitirip durur. İş parçacığı yeterli: model/embedding çağrısı ağ beklemesi (GIL serbest).

    Faz B ölçümü (50 kullanıcı, mock 1.5 sn/çağrı): 1 worker'da ajan görevi p95 75 sn
    (kuyrukta bekleme ~35 sn), 4'te 15 sn.
    """
    def loop():
        while not stop.is_set():
            _maybe_housekeeping()
            try:
                busy = run_once()
            except Exception:  # noqa: BLE001 — iş alınırken/yazılırken veritabanı koptu: iş parçacığı ölmesin
                logger.exception("worker döngüsü hata verdi; yeniden denenecek")
                busy = False
            if not busy:
                stop.wait(POLL_SECONDS)

    threads = [threading.Thread(target=loop, name=f"worker-{i}") for i in range(concurrency)]
    for th in threads:
        th.start()
    return threads


def main() -> None:
    p = argparse.ArgumentParser(description="OpsAgent arka plan işçisi")
    p.add_argument("--concurrency", type=int, default=int(os.environ.get("WORKER_CONCURRENCY", "1")),
                   help="aynı anda işlenen iş sayısı (Ollama'da kazanç OLLAMA_NUM_PARALLEL'e bağlı)")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO)
    # Yanlış AGENT_MODEL ya da eksik anahtar ilk görevde değil, açılışta görünsün.
    logger.info("worker başladı; model: %s; eşzamanlılık: %d; işler: %s", model_name(get_model()),
                a.concurrency, ", ".join(HANDLERS) or "(yok)")
    stop = threading.Event()
    threads = serve(a.concurrency, stop)
    try:
        while any(th.is_alive() for th in threads):
            threads[0].join(timeout=1)  # Ctrl+C ana iş parçacığına gelsin diye kısa bekleme
    except KeyboardInterrupt:
        logger.info("durduruluyor; elindeki işler bitiyor")
        stop.set()
        for th in threads:
            th.join()


if __name__ == "__main__":
    main()
