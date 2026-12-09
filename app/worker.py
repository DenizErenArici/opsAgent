"""Arka plan worker'ı: python -m app.worker

Kuyruktaki işleri tek tek alır. Birden fazla worker aynı anda çalışabilir (SKIP LOCKED).
Her iş üç ayrı transaction: al (commit, diğerleri RUNNING görsün) → çalıştır → sonucu yaz.
"""
import logging
import time
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager

from sqlalchemy.orm import Session

from app.agent.models import get_model
from app.core.db import SessionLocal
from app.models.enums import JobStatus, RunStatus
from app.models.tables import AgentRun, Article, Job
from app.services import agent_runs, docs, jobs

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
}

POLL_SECONDS = 1.0


def run_once(scope: Callable[[], AbstractContextManager[Session]] = SessionLocal.begin) -> bool:
    """Bir iş işler. İş yoksa False. scope: transaction açan context manager (testte değişir)."""
    with scope() as s:
        job = jobs.claim(s, list(HANDLERS))
        if job is None:
            return False
        job_id, kind, payload = job.id, job.kind, dict(job.payload)

    error = None
    try:
        with scope() as s:
            HANDLERS[kind](s, payload)
    except Exception as e:  # noqa: BLE001 — iş hatası worker'ı düşürmez; kayda geçer, yeniden denenir
        logger.exception("iş %s (%s) hata verdi", job_id, kind)
        error = f"{type(e).__name__}: {e}"

    with scope() as s:
        job = s.get(Job, job_id)
        jobs.finish(s, job, error)
        # Ajan işi denemelerini bitirdiyse run "çalışıyor"da takılı kalmasın.
        if job.status == JobStatus.FAILED and "run_id" in payload:
            run = s.get(AgentRun, uuid.UUID(payload["run_id"]))
            if run is not None and run.status == RunStatus.RUNNING:
                run.status, run.answer = RunStatus.FAILED, f"Arka plan işi başarısız: {error}"
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logger.info("worker başladı; işler: %s", ", ".join(HANDLERS) or "(yok)")
    while True:
        if not run_once():
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
