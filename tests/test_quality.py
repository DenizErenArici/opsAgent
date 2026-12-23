"""Kalite sayfası: son eval raporu (eval/reports, git dışı) + kiracının token/maliyet günlükleri."""
import json

from app.models.enums import Role
from app.models.tables import AgentRun, AgentStep
from app.services import quality


def _report(path, created, task_success, rows):
    path.write_text(json.dumps({"model": "qwen3:8b", "created_at": created, "repeats": 2,
                                "metrics": {"task_success": task_success, "source_accuracy": 1.0}, "rows": rows}),
                    encoding="utf-8")


def test_latest_report_with_previous_metrics_and_cases(as_role, tmp_path, monkeypatch):
    monkeypatch.setattr(quality, "REPORTS", tmp_path)
    _report(tmp_path / "agent-20261201-000000.json", "2026-12-01T00:00:00", 0.6, [])
    rows = [{"id": "p01", "type": "plan", "task": "Fiyat?", "failed": [], "error": False, "repeat": 0},
            {"id": "p01", "type": "plan", "task": "Fiyat?", "failed": ["cite"], "error": False, "repeat": 1}]
    _report(tmp_path / "agent-20261223-000000.json", "2026-12-23T00:00:00", 0.8, rows)
    (tmp_path / "agent-20261224-000000.log").write_text("ignored")
    data = as_role(Role.VIEWER).get("/api/v1/quality").json()["data"]
    ev = data["eval"]
    assert ev["created_at"].startswith("2026-12-23") and ev["metrics"]["task_success"] == 0.8
    assert ev["prev_metrics"]["task_success"] == 0.6
    assert ev["cases"] == [{"id": "p01", "type": "plan", "task": "Fiyat?", "passes": [True, False], "failed": ["cite"]}]


def test_no_reports_means_no_eval(as_role, tmp_path, monkeypatch):
    monkeypatch.setattr(quality, "REPORTS", tmp_path)
    assert as_role(Role.VIEWER).get("/api/v1/quality").json()["data"]["eval"] is None


def test_cost_by_day_sums_tokens_per_model(as_role, db, tmp_path, monkeypatch):
    monkeypatch.setattr(quality, "REPORTS", tmp_path)
    c = as_role(Role.VIEWER)
    before = {(d["day"], d["model"]): d for d in c.get("/api/v1/quality").json()["data"]["cost_by_day"]}
    run = AgentRun(question="x", model="test-model")
    db.add(run)
    db.flush()
    for no in (1, 2):
        db.add(AgentStep(run_id=run.id, step_no=no, type="TOOL_CALL", model="test-model",
                         input_tokens=100, output_tokens=10, cost_usd=0.5))
    db.flush()
    rows = c.get("/api/v1/quality").json()["data"]["cost_by_day"]
    mine = [r for r in rows if r["model"] == "test-model"]
    assert len(mine) == 1 and (mine[0]["input_tokens"], mine[0]["output_tokens"]) == (200, 20)
    assert float(mine[0]["cost_usd"]) == 1.0 and (mine[0]["day"], "test-model") not in before
