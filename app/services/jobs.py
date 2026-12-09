"""Postgres iş kuyruğu. Worker'lar `claim` ile iş alır; SKIP LOCKED sayesinde iki worker
aynı işi asla almaz ve birbirini beklemez (kilitli satırı atlayıp sıradakine geçer)."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, or_, select
from sqlalchemy.orm import Session

from app.models.enums import JobStatus
from app.models.tables import Job

MAX_ATTEMPTS = 3
# RUNNING bu kadar sürerse worker ölmüş sayılır. En yavaş meşru iş: 8 adım x (Gemini 60 sn x 4 deneme)
# = 32 dk; daha kısa olursa iş hâlâ çalışırken ikinci kez başlatılır.
# shortcut: süre sabit; işler uzarsa worker'ın locked_at'i düzenli güncellemesi (heartbeat) gerekir.
STALE_AFTER = timedelta(minutes=45)
BACKOFF = timedelta(seconds=5)  # 1. hata 5 sn, 2. hata 10 sn sonra yeniden
# Önce insanın beklediği işler (ajan); listede olmayan tür = arka plan (1).
# Yaşlandırma: AGING'den uzun bekleyen arka plan işi de öne geçer. Faz B ölçümü: yaşlandırmasız
# öncelikte, sürekli ajan yükünde 112 indeksleme işi 2 dk boyunca hiç başlamadı (açlık).
INTERACTIVE = {"agent_run", "agent_continue"}
AGING = timedelta(seconds=30)


def enqueue(s: Session, kind: str, payload: dict) -> Job:
    job = Job(kind=kind, payload=payload, status=JobStatus.QUEUED, attempts=0)
    s.add(job)
    s.flush()
    return job


def claim(s: Session, kinds: list[str]) -> Job | None:
    """Sıradaki işi kilitleyip RUNNING yapar. Çağıran hemen commit etmeli (diğerleri görsün)."""
    now = datetime.now(timezone.utc)
    job = s.scalar(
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
    if job is None:
        return None
    if job.attempts >= MAX_ATTEMPTS:  # bayat ve hakkı bitmiş: bir daha denenmez
        job.status, job.finished_at = JobStatus.FAILED, now
        job.error = job.error or "worker iş ortasında durdu"
        s.flush()
        return None
    job.status, job.locked_at, job.started_at = JobStatus.RUNNING, now, now
    job.attempts += 1
    s.flush()
    return job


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
