"""İş kuyruğu (Postgres jobs + SKIP LOCKED) ve worker."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import worker
from app.core.db import engine
from app.models.enums import JobStatus
from app.models.tables import Job
from app.services import jobs

TEST_KIND = "test_job"  # gerçek işlerle karışmasın diye claim bu türe göre filtrelenir


@pytest.fixture
def handlers(monkeypatch):
    calls = []

    def ok(s, payload):
        calls.append(payload)

    def boom(s, payload):
        raise RuntimeError("geçici hata")

    monkeypatch.setattr(worker, "HANDLERS", {TEST_KIND: ok, "boom": boom})
    return calls


def test_enqueue_claim_finish(db):
    job = jobs.enqueue(db, TEST_KIND, {"x": 1})
    assert job.status == JobStatus.QUEUED
    claimed = jobs.claim(db, [TEST_KIND])
    assert claimed.id == job.id and claimed.status == JobStatus.RUNNING and claimed.attempts == 1
    assert jobs.claim(db, [TEST_KIND]) is None  # sırada başka iş yok
    jobs.finish(db, claimed)
    assert claimed.status == JobStatus.DONE and claimed.finished_at is not None
    assert claimed.started_at is not None and claimed.locked_at is None  # bekleme ölçümü için kalır


def test_failed_job_retries_then_fails(db):
    job = jobs.enqueue(db, TEST_KIND, {})
    for attempt in range(1, jobs.MAX_ATTEMPTS + 1):
        job.run_after = datetime.now(timezone.utc) - timedelta(seconds=1)  # beklemeyi atla
        db.flush()
        assert jobs.claim(db, [TEST_KIND]).id == job.id
        jobs.finish(db, job, error="geçici hata")
        expected = JobStatus.FAILED if attempt == jobs.MAX_ATTEMPTS else JobStatus.QUEUED
        assert job.status == expected
    assert job.error == "geçici hata"


def test_retry_waits_before_next_attempt(db):
    job = jobs.enqueue(db, TEST_KIND, {})
    jobs.claim(db, [TEST_KIND])
    jobs.finish(db, job, error="geçici")
    assert job.run_after > datetime.now(timezone.utc)
    assert jobs.claim(db, [TEST_KIND]) is None  # bekleme süresi dolmadan alınmaz


def test_stale_running_job_is_requeued(db):
    # Worker iş ortasında öldü: RUNNING kaldı. Süre dolunca başka worker alabilmeli.
    job = jobs.enqueue(db, TEST_KIND, {})
    jobs.claim(db, [TEST_KIND])
    job.locked_at = datetime.now(timezone.utc) - jobs.STALE_AFTER - timedelta(seconds=1)
    db.flush()
    again = jobs.claim(db, [TEST_KIND])
    assert again.id == job.id and again.attempts == 2


def test_two_workers_never_take_same_job(postgres):
    # Gerçek iki bağlantı: biri kilitliyken diğeri aynı işi değil, sıradakini almalı.
    with Session(engine) as setup:
        ids = [jobs.enqueue(setup, TEST_KIND, {"n": i}).id for i in range(2)]
        setup.commit()
    try:
        with Session(engine) as w1, Session(engine) as w2:
            a = jobs.claim(w1, [TEST_KIND])  # w1 commit etmedi: satır kilitli
            b = jobs.claim(w2, [TEST_KIND])
            assert a and b and a.id != b.id
            w1.rollback()
            w2.rollback()
    finally:
        with Session(engine) as cleanup:
            cleanup.execute(delete(Job).where(Job.id.in_(ids)))
            cleanup.commit()


def test_worker_runs_handler(db, scope, handlers):
    jobs.enqueue(db, TEST_KIND, {"n": 1})
    assert worker.run_once(scope) is True
    assert handlers == [{"n": 1}]
    assert worker.run_once(scope) is False  # kuyruk boş


def test_worker_records_handler_error(db, scope, handlers):
    job = jobs.enqueue(db, "boom", {})
    assert worker.run_once(scope) is True
    db.refresh(job)
    assert job.status == JobStatus.QUEUED and "geçici hata" in job.error


def test_final_failure_marks_run_failed(db, scope, monkeypatch):
    # Review Focus: ajan işi 3 kez düşerse run sonsuza dek "çalışıyor" kalmasın.
    from app.models.enums import RunStatus
    from app.models.tables import AgentRun

    def boom(s, payload):
        raise RuntimeError("DB koptu")

    monkeypatch.setattr(worker, "HANDLERS", {"agent_run": boom})
    run = AgentRun(question="x", model="test")
    db.add(run)
    db.flush()
    job = jobs.enqueue(db, "agent_run", {"run_id": str(run.id)})
    for _ in range(jobs.MAX_ATTEMPTS):
        job.run_after = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.flush()
        worker.run_once(scope)
    db.refresh(run)
    assert job.status == JobStatus.FAILED and run.status == RunStatus.FAILED
    assert run.failure_code == "WORKER_FAILED"


def test_stale_timeout_longer_than_slowest_agent_run():
    # Review 1: iş hâlâ çalışırken "worker öldü" sanılıp ikinci kez başlatılmasın.
    # En kötü durum: her adımda Gemini 60 sn zaman aşımı x 4 deneme.
    from app.agent.adapters.gemini import HTTP_OPTIONS
    from app.services.agent_runs import MAX_STEPS

    worst_call = HTTP_OPTIONS.timeout / 1000 * HTTP_OPTIONS.retry_options.attempts
    assert jobs.STALE_AFTER.total_seconds() > MAX_STEPS * worst_call


def test_job_for_deleted_run_is_noop(db, scope, monkeypatch):
    # Review 2: seed run'ları sildikten sonra kalan iş çökmemeli.
    import uuid
    from app.agent.models import get_model
    from app.services import agent_runs
    assert agent_runs.execute_run(db, uuid.uuid4(), get_model()) is None


def test_interactive_jobs_first(db):
    # Faz B ölçümü: ajan işini bir insan bekliyor; indeksleme arka plan işi, sonra gelebilir.
    background = jobs.enqueue(db, "reindex_article", {"article_id": 1})
    interactive = jobs.enqueue(db, "agent_run", {"run_id": "x"})
    first = jobs.claim(db, ["reindex_article", "agent_run"])
    assert first.id == interactive.id
    assert jobs.claim(db, ["reindex_article", "agent_run"]).id == background.id


def test_old_background_job_is_not_starved(db):
    # Ölçümde görüldü: sürekli ajan yükünde indeksleme hiç başlamıyordu (açlık). Yaşlanan iş öne geçer.
    old = jobs.enqueue(db, "reindex_article", {"article_id": 1})
    old.created_at = datetime.now(timezone.utc) - jobs.AGING - timedelta(seconds=1)
    db.flush()
    jobs.enqueue(db, "agent_run", {"run_id": "x"})
    assert jobs.claim(db, ["reindex_article", "agent_run"]).id == old.id


def test_serve_runs_parallel_loops_and_stops(monkeypatch):
    import threading
    import time

    from app import worker

    active, peak, lock = 0, 0, threading.Lock()

    def fake_run_once():
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return True

    monkeypatch.setattr(worker, "run_once", fake_run_once)
    stop = threading.Event()
    threads = worker.serve(3, stop)
    time.sleep(0.2)
    stop.set()
    for th in threads:
        th.join(timeout=2)
    assert peak == 3 and not any(th.is_alive() for th in threads)
