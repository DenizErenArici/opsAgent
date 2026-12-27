"""Aşama 6a Task 7: kiracı türüne göre günlük ajan görevi sınırı (SIGNUP 20, DEMO 10, SEED/TEMPLATE yok)."""
import pytest
from sqlalchemy import text

from app.core import config
from app.core.errors import TooManyRequestsError
from app.models.enums import Role, TenantKind
from app.services.agent_runs import create_run


def _kind(as_owner, kind):
    with as_owner() as s:
        s.execute(text("UPDATE tenants SET kind = :k WHERE id = 1"), {"k": kind})


def _runs(db, n):
    for _ in range(n):
        create_run(db, "açık talepler", "test", None)


@pytest.mark.parametrize(("kind", "setting"), [("SIGNUP", "AGENT_RUNS_PER_DAY_SIGNUP"), ("DEMO", "AGENT_RUNS_PER_DAY_DEMO")])
def test_daily_limit_by_kind(db, as_owner, monkeypatch, kind, setting):
    monkeypatch.setattr(config, setting, 2)
    _kind(as_owner, kind)
    _runs(db, 2)
    with pytest.raises(TooManyRequestsError, match="Bugünkü görev hakkı doldu."):
        _runs(db, 1)


def test_seed_tenant_unlimited(db, monkeypatch):
    monkeypatch.setattr(config, "AGENT_RUNS_PER_DAY_SIGNUP", 1)
    monkeypatch.setattr(config, "AGENT_RUNS_PER_DAY_DEMO", 1)
    _runs(db, 3)  # kiracı 1 = SEED


def test_daily_limit_values():
    from app.core.ratelimit import daily_agent_limit
    assert [daily_agent_limit(k) for k in TenantKind] == [None, 20, 10, None]  # SEED, SIGNUP, DEMO, TEMPLATE


def test_daily_limit_message_in_api(as_role, as_owner, monkeypatch):
    monkeypatch.setattr(config, "AGENT_RUNS_PER_DAY_DEMO", 1)
    _kind(as_owner, "DEMO")
    c = as_role(Role.AGENT)
    assert c.post("/api/v1/agent/runs", json={"question": "açık talepler"}).status_code == 200
    r = c.post("/api/v1/agent/runs", json={"question": "açık talepler"})
    assert (r.status_code, r.json()["error"]["message"]) == (429, "Bugünkü görev hakkı doldu.")
