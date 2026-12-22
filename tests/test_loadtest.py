"""Trafik üreteci: yüzdelik doğru, hatalar sayılır (çökmez), uygulamaya karşı duman testi."""
import asyncio
from datetime import datetime, timedelta, timezone

import httpx

from app.main import app
from loadtest.__main__ import assign, run
from loadtest.compare import compare
from loadtest.dbmetrics import queue_metrics
from loadtest.stats import Recorder, percentile


def test_percentile():
    v = list(range(1, 101))
    assert (percentile(v, 50), percentile(v, 95), percentile(v, 99)) == (50, 95, 99)
    assert percentile([], 95) == 0.0
    assert percentile([7], 99) == 7


def test_assign_mix():
    kinds = assign(50, (70, 20, 10))
    assert (kinds.count("rep"), kinds.count("agent"), kinds.count("editor")) == (35, 10, 5)
    assert assign(2, (100, 0, 0)) == ["rep", "rep"]


def test_errors_are_counted_not_raised():
    transport = httpx.MockTransport(lambda req: httpx.Response(500, json={"success": False}))
    rec, _ = asyncio.run(run("http://x", 1, 1.0, 0, (100, 0, 0), transport=transport))
    s = rec.summary(1.0)
    assert s["GET /tickets"]["error_rate"] == 1.0


def test_connection_errors_are_counted():
    def boom(req):
        raise httpx.ConnectError("sunucu kapalı")
    rec, _ = asyncio.run(run("http://x", 1, 1.0, 0, (0, 0, 100), transport=httpx.MockTransport(boom)))
    assert rec.summary(1.0)["GET /articles"]["error_rate"] == 1.0


def test_smoke_against_app(client):
    # client fixture'ı: uygulama test DB'sinde (rollback). Tek kullanıcı: oturum paylaşılıyor.
    rec, took = asyncio.run(run("http://testserver", 1, 2.0, 0, (100, 0, 0),
                                transport=httpx.ASGITransport(app=app)))
    s = rec.summary(took)
    assert s["GET /tickets"]["count"] >= 1 and s["GET /tickets"]["errors"] == 0


def test_queue_metrics(db):
    from app.models.tables import Job
    since = datetime.now(timezone.utc) - timedelta(seconds=1)
    t0 = datetime.now(timezone.utc)
    db.add_all([Job(kind="x", payload={}, created_at=t0, started_at=t0 + timedelta(milliseconds=100)),
                Job(kind="x", payload={}, created_at=t0, started_at=t0 + timedelta(milliseconds=300)),
                Job(kind="x", payload={}, created_at=t0)])
    db.flush()
    m = queue_metrics(db, since)
    assert m["jobs"] == 3 and m["jobs_never_started"] == 1
    assert (m["queue_wait_p50_ms"], m["queue_wait_p95_ms"]) == (100, 300)
    assert m["queue_wait_p95_by_kind"] == {"x": 300}


def test_compare():
    a = {"endpoints": {"GET /t": {"p95": 200, "error_rate": 0.1}}}
    b = {"endpoints": {"GET /t": {"p95": 100, "error_rate": 0.0}}}
    assert compare(a, b) == [("GET /t", 200, 100, -50.0, 0.1, 0.0)]


def test_keys_round_robin():
    from loadtest.__main__ import keys_for_users
    assert keys_for_users(["a", "b", "c"], 6) == ["a", "b", "c", "a", "b", "c"]
    assert keys_for_users([], 2) == [None, None]


def test_multiple_api_keys_used():
    seen = set()

    def handler(request):
        seen.add(request.headers.get("authorization"))
        return httpx.Response(200, json={"success": True, "data": []})
    asyncio.run(run("http://x", 3, 0.3, 0, (100, 0, 0), transport=httpx.MockTransport(handler),
                    api_keys=["k1", "k2", "k3"]))
    assert seen == {"Bearer k1", "Bearer k2", "Bearer k3"}


def test_case_ids_from_tenant(db):
    from app.core.tenancy import set_tenant
    from loadtest.explain import case_ids
    set_tenant(db, 2)
    ids = case_ids(db)
    assert ids["ticket"] > 1_000_000 and ids["customer"] > 1_000_000
    set_tenant(db, 1)
    assert case_ids(db)["ticket"] < 1_000_000
