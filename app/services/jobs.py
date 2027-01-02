"""Postgres iş kuyruğu. Worker'lar `claim` ile iş alır; SKIP LOCKED sayesinde iki worker
aynı işi asla almaz ve birbirini beklemez (kilitli satırı atlayıp sıradakine geçer)."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.orm import Session

from app.models.enums import JobStatus
from app.models.tables import Job

MAX_ATTEMPTS = 3
# Heartbeat: iş sürerken worker locked_at'i HEARTBEAT'te bir günceller (app/worker.py::_heartbeat).
# STALE_AFTER boyunca güncellenmezse worker ölmüş sayılır ve iş yeniden alınır. Eskiden sabit 45 dk
# vardı; Ollama + reranker'ın en kötü süresi (8 adım x (300 sn model + 10 x 60 sn reranker)) bunu
# geçebiliyordu: run hâlâ çalışırken ikinci kez başlatılırdı (denetim, 13 Aralık).
HEARTBEAT = timedelta(seconds=60)
STALE_AFTER = timedelta(minutes=5)
# Takılı işleyici (inceleme #3, 15 Aralık): heartbeat ayrı thread'de olduğu için takılan iş de
# "canlı" görünüyordu ve hiç bayat sayılmıyordu. MAX_RUNTIME'dan sonra beat yazmaz → iş STALE_AFTER
# sonra yeniden alınır, MAX_ATTEMPTS bitince FAILED. En kötü run ~2 sa (yukarıdaki hesap); pay bırakıldı.
# Sınır: Python thread'i öldüremez; takılı thread bir worker yuvasını tutmaya devam eder.
MAX_RUNTIME = timedelta(hours=2, minutes=30)
BACKOFF = timedelta(seconds=5)  # 1. hata 5 sn, 2. hata 10 sn sonra yeniden
# Önce insanın beklediği işler (ajan); listede olmayan tür = arka plan (1).
# Yaşlandırma: AGING'den uzun bekleyen arka plan işi de öne geçer. Faz B ölçümü: yaşlandırmasız
# öncelikte, sürekli ajan yükünde 112 indeksleme işi 2 dk boyunca hiç başlamadı (açlık).
INTERACTIVE = {"agent_run", "agent_continue", "external_action", "severity"}
AGING = timedelta(seconds=30)
# Aynı anda en çok bu kadar tarama: bir tarama saatlerce sürebilir; hepsi birden başlarsa ajan işi bekler.
MAX_CRAWLS = 2
CRAWL_SLOTS = 727002  # danışma kilidi: iki worker aynı anda sayıp ikisi de yer var sanmasın


def enqueue(s: Session, kind: str, payload: dict, run_after: datetime | None = None) -> Job:
    job = Job(kind=kind, payload=payload, status=JobStatus.QUEUED, attempts=0)
    if run_after is not None:  # boşsa veritabanı now() yazar
        job.run_after = run_after
    s.add(job)
    s.flush()
    return job


def claim(s: Session, kinds: list[str]) -> Job | None:
    """Sıradaki işi kilitleyip RUNNING yapar. Çağıran hemen commit etmeli (diğerleri görsün).

    Dönen iş FAILED ise: denemesi bitmiş bayat iş kapatıldı; çalıştırılmaz, çağıran sonucunu işler
    (ör. bağlı run'ı FAILED yapar). None = alınacak iş yok."""
    now = datetime.now(timezone.utc)
    job = _next(s, kinds, now)
    if job is not None and job.kind == "crawl" and job.attempts < MAX_ATTEMPTS:
        s.execute(select(func.pg_advisory_xact_lock(CRAWL_SLOTS)))
        running = s.scalar(select(func.count()).select_from(Job).where(
            Job.kind == "crawl", Job.status == JobStatus.RUNNING, Job.locked_at >= now - STALE_AFTER))
        if running >= MAX_CRAWLS:
            job = _next(s, [k for k in kinds if k != "crawl"], now)
    if job is None:
        return None
    if job.attempts >= MAX_ATTEMPTS:  # bayat ve hakkı bitmiş: bir daha denenmez
        job.status, job.finished_at, job.locked_at = JobStatus.FAILED, now, None
        job.error = job.error or "worker iş ortasında durdu"
        s.flush()
        return job
    job.status, job.locked_at, job.started_at = JobStatus.RUNNING, now, now
    job.attempts += 1
    s.flush()
    return job


def _next(s: Session, kinds: list[str], now: datetime) -> Job | None:
    return s.scalar(
        select(Job)
        .where(Job.kind.in_(kinds), or_(
            and_(Job.status == JobStatus.QUEUED, Job.run_after <= now),
            # Worker iş ortasında öldüyse iş RUNNING'de takılı kalmasın.
            and_(Job.status == JobStatus.RUNNING, Job.locked_at < now - STALE_AFTER),
        ))
        .order_by(case((Job.kind.in_(INTERACTIVE), 0), (Job.created_at < now - AGING, 0), else_=1),
                  Job.id).limit(1)
        .with_for_update(skip_locked=True)
    )


def beat(s: Session, job_id: int) -> None:
    """Heartbeat: iş hâlâ çalışıyor. Sadece RUNNING işte (bitmiş işin kilidi geri gelmesin) ve
    MAX_RUNTIME dolmadıysa (takılı iş sonsuza dek canlı görünmesin)."""
    now = datetime.now(timezone.utc)
    s.execute(update(Job).where(Job.id == job_id, Job.status == JobStatus.RUNNING,
                                Job.started_at > now - MAX_RUNTIME)
              .values(locked_at=now))


def finish(s: Session, job: Job, error: str | None = None) -> None:
    now = datetime.now(timezone.utc)
    job.locked_at = None
    if error is None:
        job.status, job.finished_at = JobStatus.DONE, now
    elif job.attempts >= MAX_ATTEMPTS:
        job.status, job.error, job.finished_at = JobStatus.FAILED, error, now
    else:
        job.status, job.error = JobStatus.QUEUED, error
        job.run_after = now + BACKOFF * 2 ** (job.attempts - 1)
    s.flush()
