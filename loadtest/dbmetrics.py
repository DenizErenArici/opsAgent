"""Kuyruk ve run metrikleri: HTTP'den görünmeyen kısım (worker ne kadar geride?)."""
from collections import defaultdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import RunStatus
from app.models.tables import AgentRun, Job

from .stats import percentile


def queue_metrics(s: Session, since: datetime) -> dict:
    """since'ten sonra oluşan işler/run'lar. Bekleme = started_at - created_at (son deneme)."""
    jobs = s.execute(select(Job.kind, Job.created_at, Job.started_at)
                     .where(Job.created_at >= since)).all()
    waits, by_kind = [], defaultdict(list)
    for kind, created, started in jobs:
        if started is not None:
            ms = (started - created).total_seconds() * 1000
            waits.append(ms)
            by_kind[kind].append(ms)
    runs = s.execute(select(AgentRun.created_at, AgentRun.finished_at, AgentRun.status)
                     .where(AgentRun.created_at >= since)).all()
    took = [(f - c).total_seconds() * 1000 for c, f, st in runs
            if f is not None and st != RunStatus.RUNNING]
    return {"jobs": len(jobs), "jobs_never_started": len(jobs) - len(waits),
            "queue_wait_p50_ms": round(percentile(waits, 50)),
            "queue_wait_p95_ms": round(percentile(waits, 95)),
            "queue_wait_p95_by_kind": {k: round(percentile(v, 95)) for k, v in sorted(by_kind.items())},
            "runs": len(runs), "runs_unfinished": sum(1 for _, _, st in runs if st == RunStatus.RUNNING),
            "run_p50_ms": round(percentile(took, 50)), "run_p95_ms": round(percentile(took, 95))}
