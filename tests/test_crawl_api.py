"""Aşama 5c Task 5: Ayarlar > Bilgi kaynağı API'si (sahip)."""
import socket

import pytest
from sqlalchemy import select

from app.models.enums import JobStatus
from app.models.tables import CrawlSource, Job
from app.services import audit

BODY = {"start_url": "https://help.example.com/", "active": True, "max_pages": 50, "max_depth": 2, "interval_days": 7}


@pytest.fixture
def public_dns(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))])


def test_get_empty_then_put_then_get(as_role, public_dns):
    c = as_role("OWNER")
    assert c.get("/api/v1/crawl").json()["data"] is None
    r = c.put("/api/v1/crawl", json=BODY)
    d = r.json()["data"]
    assert r.status_code == 200 and d["start_url"] == BODY["start_url"] and d["max_pages"] == 50
    assert d["last_status"] is None and d["pages_seen"] == 0
    assert c.get("/api/v1/crawl").json()["data"]["max_depth"] == 2


def test_put_rejects_internal_and_out_of_range(as_role, monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port))])
    c = as_role("OWNER")
    r = c.put("/api/v1/crawl", json=BODY)
    assert r.status_code == 400 and "iç ağ" in r.json()["error"]["message"]
    for bad in [{"max_pages": 0}, {"max_pages": 1001}, {"max_depth": 6}, {"interval_days": 31}, {"start_url": "x" * 501}]:
        assert c.put("/api/v1/crawl", json={**BODY, **bad}).status_code == 422, bad


def test_run_queues_job(as_role, public_dns, db):
    c = as_role("OWNER")
    assert c.post("/api/v1/crawl/run").status_code == 400  # kaynak yok
    c.put("/api/v1/crawl", json=BODY)  # ilk kayıt hemen bir tarama kuyruğa koyar
    assert len(db.scalars(select(Job).where(Job.kind == "crawl", Job.status == JobStatus.QUEUED)).all()) == 1
    r = c.post("/api/v1/crawl/run")
    assert r.status_code == 409  # zaten sırada: ikinci tarama açılmaz
    db.execute(Job.__table__.update().where(Job.kind == "crawl").values(status=JobStatus.DONE))
    r = c.post("/api/v1/crawl/run")
    assert r.status_code == 200 and r.json()["data"] == {"queued": True}


@pytest.mark.parametrize("role", ["APPROVER", "AGENT", "VIEWER"])
def test_owner_only(as_role, role):
    c = as_role(role)
    assert c.get("/api/v1/crawl").status_code == 403
    assert c.put("/api/v1/crawl", json=BODY).status_code == 403
    assert c.post("/api/v1/crawl/run").status_code == 403


def test_article_out_shows_source(as_role):
    d = as_role("VIEWER").get("/api/v1/articles").json()["data"]
    assert {"source", "source_url"} <= set(d[0]) and d[0]["source"] == "MANUAL"


def test_source_is_per_tenant(tenant2, as_role, public_dns, db):  # tenant2 önce (kilit)
    from app.core.tenancy import set_tenant
    from app.models.tables import CrawlSource
    set_tenant(db, tenant2)
    db.add(CrawlSource(start_url="https://rezervix.example.com/"))
    db.flush()
    set_tenant(db, 1)
    c = as_role("OWNER")
    assert c.get("/api/v1/crawl").json()["data"] is None  # Rezervix'in kaynağı görünmez
    assert c.post("/api/v1/crawl/run").status_code == 400
    c.put("/api/v1/crawl", json=BODY)
    set_tenant(db, tenant2)
    [r] = db.query(CrawlSource).all()
    assert r.start_url == "https://rezervix.example.com/"


def test_settings_change_is_audited(as_role, public_dns, db):
    c = as_role("OWNER")
    c.put("/api/v1/crawl", json=BODY)
    c.put("/api/v1/crawl", json={**BODY, "active": False})
    c.put("/api/v1/crawl", json={**BODY, "active": False})  # değişiklik yok: kayıt yok
    events = audit.history(db, "crawl_source", db.scalar(select(CrawlSource.id)))
    assert [(e.before, e.after) for e in events] == [(None, BODY), (BODY, {**BODY, "active": False})]
