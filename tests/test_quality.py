"""Kalite sayfası: son eval raporu (eval/reports, git dışı) + kiracının token/maliyet günlükleri."""
import json

from app.models.enums import Role
from app.models.tables import AgentRun, AgentStep
from app.services import eval_reports


def _report(path, created, task_success, rows):
    path.write_text(json.dumps({"model": "qwen3:8b", "created_at": created, "repeats": 2,
                                "metrics": {"task_success": task_success, "source_accuracy": 1.0}, "rows": rows}),
                    encoding="utf-8")


def test_latest_report_with_previous_metrics_and_cases(as_role, tmp_path, monkeypatch):
    monkeypatch.setattr(eval_reports, "REPORTS", tmp_path)
    rows = [{"id": "p01", "type": "plan", "task": "Fiyat?", "failed": [], "error": False, "repeat": 0},
            {"id": "p01", "type": "plan", "task": "Fiyat?", "failed": ["cite"], "error": False, "repeat": 1}]
    _report(tmp_path / "agent-20261201-000000.json", "2026-12-01T00:00:00", 0.6, rows[:1])  # aynı vaka seti
    _report(tmp_path / "agent-20261223-000000.json", "2026-12-23T00:00:00", 0.8, rows)
    (tmp_path / "agent-20261224-000000.log").write_text("ignored")
    data = as_role(Role.VIEWER).get("/api/v1/quality").json()["data"]
    ev = data["eval"]
    assert ev["created_at"].startswith("2026-12-23") and ev["metrics"]["task_success"] == 0.8
    assert ev["prev_metrics"]["task_success"] == 0.6
    assert ev["cases"] == [{"id": "p01", "type": "plan", "task": "Fiyat?", "passes": [True, False], "failed": ["cite"]}]


def test_unmeasured_metric_is_left_out(as_role, tmp_path, monkeypatch):
    # Ret vakası olmayan küçük bir koşuda refusal_accuracy None yazılır; sayfa 500 vermemeli.
    monkeypatch.setattr(eval_reports, "REPORTS", tmp_path)
    (tmp_path / "agent-20261226-000000.json").write_text(json.dumps(
        {"model": "qwen3:8b", "created_at": "2026-12-26T00:00:00", "repeats": 1,
         "metrics": {"task_success": 1.0, "refusal_accuracy": None}, "rows": []}), encoding="utf-8")
    res = as_role(Role.VIEWER).get("/api/v1/quality")
    assert res.status_code == 200
    assert res.json()["data"]["eval"]["metrics"] == {"task_success": 1.0}


def test_previous_is_the_last_run_with_the_same_cases(as_role, tmp_path, monkeypatch):
    # 5 vakalık bir deneme koşusu 40 vakalık koşuyla kıyaslanmaz: önceki = aynı vaka setli en yakın rapor.
    monkeypatch.setattr(eval_reports, "REPORTS", tmp_path)
    full = [{"id": c, "failed": [], "error": False, "repeat": 0} for c in ("p01", "r01", "x01")]
    _report(tmp_path / "agent-20261220-000000.json", "2026-12-20T00:00:00", 0.6, full)
    _report(tmp_path / "agent-20261222-000000.json", "2026-12-22T00:00:00", 0.7, full[:1])
    _report(tmp_path / "agent-20261223-000000.json", "2026-12-23T00:00:00", 0.8, list(reversed(full)))
    ev = as_role(Role.VIEWER).get("/api/v1/quality").json()["data"]["eval"]
    assert ev["metrics"]["task_success"] == 0.8 and ev["prev_metrics"]["task_success"] == 0.6
    _report(tmp_path / "agent-20261224-000000.json", "2026-12-24T00:00:00", 1.0, full[:2])
    assert as_role(Role.VIEWER).get("/api/v1/quality").json()["data"]["eval"]["prev_metrics"] is None


def test_no_reports_means_no_eval(as_role, tmp_path, monkeypatch):
    monkeypatch.setattr(eval_reports, "REPORTS", tmp_path)
    assert as_role(Role.VIEWER).get("/api/v1/quality").json()["data"]["eval"] is None


def test_cost_by_day_sums_tokens_per_model(as_role, db, tmp_path, monkeypatch):
    monkeypatch.setattr(eval_reports, "REPORTS", tmp_path)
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


def test_signup_tenant_sees_no_eval_reports(client, tmp_path, monkeypatch):
    # Eval raporları ürünün kendi ölçümü (Defterix verisiyle): kayıtla gelen şirket görmez, kendi maliyetini görür.
    monkeypatch.setattr(eval_reports, "REPORTS", tmp_path)
    _report(tmp_path / "agent-20261223-000000.json", "2026-12-23T00:00:00", 0.8, [])
    signup = {"x-test-kind": "SIGNUP"}
    res = client.get("/api/v1/quality", headers=signup)
    assert res.status_code == 200 and res.json()["data"]["eval"] is None
    assert "cost_by_day" in res.json()["data"]
    for path in ("/api/v1/evals/agent", "/api/v1/evals/reports/agent-20261223-000000.json",
                 "/api/v1/evals/reports/x/cases/p01/0", "/api/v1/evals/compare?a=x&b=y"):
        assert client.get(path, headers=signup).status_code == 403, path
    assert client.get("/api/v1/quality", headers={"x-test-kind": "DEMO"}).json()["data"]["eval"] is not None
    assert client.get("/api/v1/evals/agent", headers={"x-test-kind": "DEMO"}).status_code == 200
