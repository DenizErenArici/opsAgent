"""İş kuyruğu (Postgres jobs + SKIP LOCKED) ve worker."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete

from app import worker
from app.core.db import tenant_session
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


def test_exhausted_stale_job_is_closed_and_unlocked(db):
    # Hakkı bitmiş bayat iş FAILED kapanırken kilit zamanı da silinmeli (finish() gibi; inceleme 13 Aralık).
    job = jobs.enqueue(db, TEST_KIND, {})
    jobs.claim(db, [TEST_KIND])
    job.attempts = jobs.MAX_ATTEMPTS
    job.locked_at = datetime.now(timezone.utc) - jobs.STALE_AFTER - timedelta(seconds=1)
    db.flush()
    closed = jobs.claim(db, [TEST_KIND])
    assert closed.id == job.id and closed.status == JobStatus.FAILED
    assert closed.locked_at is None


def test_two_workers_never_take_same_job(postgres):
    # Gerçek iki bağlantı: biri kilitliyken diğeri aynı işi değil, sıradakini almalı.
    with tenant_session(1) as setup:
        ids = [jobs.enqueue(setup, TEST_KIND, {"n": i}).id for i in range(2)]
        setup.commit()
    try:
        with tenant_session(1) as w1, tenant_session(1) as w2:
            a = jobs.claim(w1, [TEST_KIND])  # w1 commit etmedi: satır kilitli
            b = jobs.claim(w2, [TEST_KIND])
            assert a and b and a.id != b.id
            w1.rollback()
            w2.rollback()
    finally:
        with tenant_session(1) as cleanup:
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


def test_stale_timeout_tolerates_missed_heartbeats():
    # İş ne kadar uzun sürerse sürsün heartbeat locked_at'i tazeler; eşik birkaç vuruş kaçırmaya dayanmalı
    # (tek bir yavaş DB yazımı işi "ölü" yapmasın). Eskiden eşik en yavaş run'a göre seçiliyordu.
    assert jobs.STALE_AFTER >= 4 * jobs.HEARTBEAT


def test_beat_refreshes_only_running_job(db):
    job = jobs.enqueue(db, TEST_KIND, {})
    jobs.claim(db, [TEST_KIND])
    old = datetime.now(timezone.utc) - timedelta(minutes=10)
    job.locked_at = old
    db.flush()
    jobs.beat(db, job.id)
    db.refresh(job)
    assert job.locked_at > old
    jobs.finish(db, job)  # bitti: locked_at None
    jobs.beat(db, job.id)
    db.refresh(job)
    assert job.locked_at is None  # bitmiş işin kilidi geri gelmez


def test_hung_job_stops_beating_and_is_reclaimed(db):
    # Review #3: takılı işleyici heartbeat'i sonsuza dek sürdürüyordu, iş hiç bayat sayılmıyordu.
    # MAX_RUNTIME'dan sonra beat locked_at'i tazelemez → STALE_AFTER sonra başka worker alır.
    job = jobs.enqueue(db, TEST_KIND, {})
    jobs.claim(db, [TEST_KIND])
    stale = datetime.now(timezone.utc) - jobs.STALE_AFTER - timedelta(seconds=1)
    job.started_at = datetime.now(timezone.utc) - jobs.MAX_RUNTIME - timedelta(seconds=1)
    job.locked_at = stale
    db.flush()
    jobs.beat(db, job.id)
    db.refresh(job)
    assert job.locked_at == stale  # süre doldu: vuruş yazılmadı
    again = jobs.claim(db, [TEST_KIND])
    assert again.id == job.id and again.attempts == 2


def test_max_runtime_covers_slowest_run():
    # En kötü run: 8 adım x (300 sn model + 10 x 60 sn reranker) = 2 sa. Altında olursa sağlam run kesilir.
    assert jobs.MAX_RUNTIME > timedelta(hours=2)


def test_late_return_does_not_overwrite_reclaimed_job(db, scope, monkeypatch):
    # Takılı işleyici sonunda dönerse, iş bu arada başka worker'a geçmişse onun kaydını ezmemeli.
    def reclaimed_meanwhile(s, payload):
        job = s.get(Job, payload["id"])
        job.attempts += 1  # başka bir worker bayat işi yeniden aldı
        job.locked_at = datetime.now(timezone.utc)
        s.flush()

    monkeypatch.setattr(worker, "HANDLERS", {TEST_KIND: reclaimed_meanwhile})
    job = jobs.enqueue(db, TEST_KIND, {})
    job.payload = {"id": job.id}
    db.flush()
    worker.run_once(scope)
    db.refresh(job)
    assert job.status == JobStatus.RUNNING and job.attempts == 2  # DONE yazılmadı


def test_stale_job_out_of_attempts_marks_run_failed(db, scope):
    # Denetim (13 Aralık): worker aynı run'da 3 kez öldüyse claim işi FAILED yapıyordu ama run
    # "çalışıyor"da kalıyordu (panel sonsuza dek yeniler).
    from app.models.enums import RunStatus
    from app.models.tables import AgentRun

    run = AgentRun(question="x", model="test")
    db.add(run)
    db.flush()
    job = jobs.enqueue(db, "agent_run", {"run_id": str(run.id)})
    job.status, job.attempts = JobStatus.RUNNING, jobs.MAX_ATTEMPTS
    job.locked_at = datetime.now(timezone.utc) - jobs.STALE_AFTER - timedelta(seconds=1)
    db.flush()
    assert worker.run_once(scope) is True
    db.refresh(run)
    assert job.status == JobStatus.FAILED and run.status == RunStatus.FAILED
    assert run.failure_code == "WORKER_FAILED"


def test_heartbeat_runs_while_job_runs(handlers, db, scope, monkeypatch):
    import time
    beats = []
    monkeypatch.setattr(jobs, "HEARTBEAT", timedelta(seconds=0.05))
    monkeypatch.setattr(jobs, "beat", lambda s, job_id: beats.append(job_id))
    monkeypatch.setattr(worker, "HANDLERS", {TEST_KIND: lambda s, p: time.sleep(0.3)})
    job = jobs.enqueue(db, TEST_KIND, {})
    worker.run_once(scope)
    assert beats and set(beats) == {job.id}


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


def test_worker_switches_tenant_per_job(db, scope, monkeypatch):
    # Review Focus 4: worker kiracısız uyanır, her işi o işin kiracısıyla çalıştırır.
    from sqlalchemy import text

    from app.core.tenancy import set_tenant

    seen = []
    monkeypatch.setattr(worker, "HANDLERS", {TEST_KIND: lambda s, p: seen.append(
        s.scalar(text("SELECT current_setting('app.tenant_id', true)")))})
    for tenant in (1, 2):
        set_tenant(db, tenant)  # iş, enqueue anındaki kiracıyı tenant_id olarak alır
        jobs.enqueue(db, TEST_KIND, {})
    db.commit()
    set_tenant(db, 1)  # worker'ın oturumu başka kiracıda olsa bile işin kiracısına geçmeli
    worker.run_once(scope)
    worker.run_once(scope)
    assert seen == ["1", "2"]


def test_failed_job_marks_run_of_its_own_tenant(db, scope, monkeypatch):
    # Denemesi biten ajan işi, run'ı kendi kiracısında FAILED yapmalı (oturum başka kiracıdayken de).
    import uuid as _uuid

    from app.core.tenancy import set_tenant
    from app.models.enums import RunStatus
    from app.models.tables import AgentRun

    def boom(s, p):
        raise RuntimeError("hep hata")

    monkeypatch.setattr(worker, "HANDLERS", {"agent_run": boom})
    monkeypatch.setattr(jobs, "MAX_ATTEMPTS", 1)
    set_tenant(db, 2)
    run = AgentRun(question="rezervix sorusu", model="test")
    db.add(run)
    db.flush()
    jobs.enqueue(db, "agent_run", {"run_id": str(run.id)})
    db.commit()
    run_id = run.id
    set_tenant(db, 1)
    worker.run_once(scope)
    set_tenant(db, 2)
    db.expire_all()
    assert db.get(AgentRun, _uuid.UUID(str(run_id))).status == RunStatus.FAILED


def test_worker_thread_survives_a_database_error(monkeypatch):
    import threading
    calls = []
    stop = threading.Event()

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("bağlantı koptu")
        stop.set()
        return True

    monkeypatch.setattr(worker, "_maybe_housekeeping", lambda: None)
    monkeypatch.setattr(worker, "run_once", flaky)
    monkeypatch.setattr(worker, "POLL_SECONDS", 0.01)
    (th,) = worker.serve(1, stop)
    th.join(timeout=3)
    stop.set()
    assert len(calls) == 2


def test_job_deleted_while_running_is_ignored(db, scope, monkeypatch):
    def vanish(s, p):  # süresi dolan demo şirketi silinirken işi de silinir
        s.execute(delete(Job).where(Job.kind == TEST_KIND))
    monkeypatch.setattr(worker, "HANDLERS", {TEST_KIND: vanish})
    jobs.enqueue(db, TEST_KIND, {})
    db.commit()
    assert worker.run_once(scope) is True


def test_crawls_leave_worker_slots_for_other_jobs(db):
    kinds = ["crawl", TEST_KIND]
    crawls = [jobs.enqueue(db, "crawl", {"source_id": i}) for i in range(jobs.MAX_CRAWLS + 1)]
    for c in crawls:  # en eski işler onlar: sıra onlarda
        c.created_at = datetime.now(timezone.utc) - timedelta(hours=1)
    other = jobs.enqueue(db, TEST_KIND, {})
    got = [jobs.claim(db, kinds) for _ in range(jobs.MAX_CRAWLS + 1)]
    assert [j.id for j in got] == [c.id for c in crawls[:jobs.MAX_CRAWLS]] + [other.id]
    assert jobs.claim(db, kinds) is None
    jobs.finish(db, crawls[0])
    assert jobs.claim(db, kinds).id == crawls[-1].id
