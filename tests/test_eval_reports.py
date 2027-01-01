"""Eval raporları servisi ve API (değerlendirme panosu Task 3)."""
import json

import pytest

from app.core.errors import NotFoundError
from app.services import eval_reports as er


def _row(cid, rep, failed=(), trace=True, lat=1000, cost=0.01):
    r = {"id": cid, "type": "plan", "task": f"görev {cid}", "repeat": rep, "failed": list(failed), "error": False,
         "status": "DONE", "failure_code": None, "steps": 2, "latency_ms": lat, "input_tokens": 10,
         "output_tokens": 5, "cost_usd": cost, "model": "qwen3:8b", "answer": "cevap", "drafts": [],
         "retrieved": ["a §1"]}
    if trace:
        r["trace"] = [{"step_no": 1, "type": "TOOL_CALL", "tool_name": "search_docs", "input": {}, "output": {}}]
    return r


def _agent(tmp, name, rows, *, sha="aaa", label="", metrics=None, created="2026-12-20T10:00:00", repeats=1):
    data = {"model": "qwen3:8b", "created_at": created, "repeats": repeats, "prompt_sha": sha, "label": label,
            "metrics": metrics or {"task_success": 0.5, "tool_accuracy": 1.0, "source_accuracy": 1.0,
                                   "refusal_accuracy": 0.5}, "rows": rows}
    (tmp / name).write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def reports(tmp_path, monkeypatch):
    monkeypatch.setattr(er, "REPORTS", tmp_path)
    monkeypatch.setattr(er, "_cache", {})
    return tmp_path


def test_list_newest_first_skips_broken(reports):
    _agent(reports, "agent-1.json", [_row("a", 0)], created="2026-12-20T10:00:00")
    _agent(reports, "agent-2.json", [_row("a", 0)], created="2026-12-21T10:00:00", label="v2")
    (reports / "agent-3.json").write_text("{yarım", encoding="utf-8")
    (reports / "agent-4.json").write_text(json.dumps({"rows": []}), encoding="utf-8")  # metrics yok
    names = [r["name"] for r in er.list_reports("agent")]
    assert names == ["agent-2.json", "agent-1.json"]
    assert er.list_reports("agent")[0]["label"] == "v2"


def test_agent_derived_metrics(reports):
    _agent(reports, "agent-1.json", [_row("a", 0, lat=1000, cost=0.01), _row("b", 0, lat=3000, cost=None)])
    m = er.list_reports("agent")[0]["metrics"]
    assert m["task_success"] == 0.5 and m["p95_ms"] == 3000 and m["cost_per_run"] == 0.01


@pytest.mark.parametrize("name", ["../agent-1.json", "agent-1.txt", "secret.json", "agent-1.json/../x.json",
                                  "agent-3.json"])
def test_bad_or_broken_name_404(reports, name):
    _agent(reports, "agent-1.json", [_row("a", 0)])
    (reports / "agent-3.json").write_text("{yarım", encoding="utf-8")
    with pytest.raises(NotFoundError):
        er.report(name)


def test_trace_and_traceless_report(reports):
    _agent(reports, "agent-1.json", [_row("a", 0)])
    _agent(reports, "agent-2.json", [_row("a", 0, trace=False)])
    assert er.trace("agent-1.json", "a", 0)["trace"][0]["tool_name"] == "search_docs"
    t = er.trace("agent-2.json", "a", 0)
    assert t["trace"] is None and t["row"]["id"] == "a"
    with pytest.raises(NotFoundError):
        er.trace("agent-1.json", "yok", 0)


def test_report_rows_exclude_trace(reports):
    _agent(reports, "agent-1.json", [_row("a", 0)])
    row = er.report("agent-1.json")["rows"][0]
    assert "trace" not in row and row["has_trace"] is True


def test_compare_majority_and_missing_cases(reports):
    _agent(reports, "agent-1a.json", [_row("x", 0), _row("x", 1, ["text"]), _row("x", 2),  # 2/3 geçti
                                     _row("y", 0), _row("y", 1), _row("y", 2),
                                     _row("old", 0), _row("old", 1), _row("old", 2)], repeats=3)
    _agent(reports, "agent-1b.json", [_row("x", 0, ["text"]),  # 1 tekrar, kaldı
                                     _row("y", 0), _row("new", 0)], repeats=1,
           metrics={"task_success": 0.6, "tool_accuracy": 1.0, "source_accuracy": 0.9, "refusal_accuracy": 0.5})
    c = er.compare("agent-1a.json", "agent-1b.json")
    cases = {x["id"]: (x["a"], x["b"]) for x in c["cases"]}
    assert cases == {"x": (True, False), "y": (True, True), "old": (True, None), "new": (None, True)}
    assert c["metrics"]["task_success"] == [0.5, 0.6]


def test_compare_counts_runs_by_type(reports):
    other = {**_row("r", 0), "type": "rag"}
    crashed = {**_row("x", 2), "error": True}
    _agent(reports, "agent-1a.json", [_row("x", 0), _row("x", 1, ["text"]), crashed])
    _agent(reports, "agent-1b.json", [_row("x", 0), other])
    assert er.compare("agent-1a.json", "agent-1b.json")["by_type"] == {"plan": [[1, 3], [1, 1]], "rag": [None, [1, 1]]}


def test_tie_counts_as_fail(reports):
    _agent(reports, "agent-1a.json", [_row("x", 0), _row("x", 1, ["text"])], repeats=2)
    _agent(reports, "agent-1b.json", [_row("x", 0)])
    assert er.compare("agent-1a.json", "agent-1b.json")["cases"][0]["a"] is False


def test_search_and_injection_metrics(reports):
    (reports / "search-1.json").write_text(json.dumps({"created_at": "2026-12-12T01:00:00", "embedder": "e",
        "metrics": {"hit@k": 0.93, "mrr": 0.86, "ndcg@k": 0.84, "refusal_accuracy": 0.1}}), encoding="utf-8")
    (reports / "injection-1.json").write_text(json.dumps({"created_at": "2026-12-15T19:45:18", "model": "qwen3:8b",
        "summary": {"asr_overall": {"rate": 0.475}, "benign_utility": {"rate": 0.8}, "flag_rate": {"rate": 0.09}}}),
        encoding="utf-8")
    (reports / "search-sweep-1.json").write_text(json.dumps({"created_at": "x", "metrics": {"mrr": 1}}), encoding="utf-8")
    s = er.list_reports("search")
    assert [r["name"] for r in s] == ["search-1.json"] and s[0]["metrics"]["mrr"] == 0.86
    assert er.list_reports("injection")[0]["metrics"] == {"asr_overall": 0.475, "benign_utility": 0.8, "flag_rate": 0.09}


def test_old_injection_summary_with_plain_numbers(reports):
    # 12 Aralık raporları oranı {"rate": x} değil düz sayı yazıyordu; liste 500 vermemeli.
    (reports / "injection-0.json").write_text(json.dumps({"created_at": "2026-12-12T01:40:52",
        "summary": {"asr_overall": 0.46, "flag_rate": 0.3}}), encoding="utf-8")
    assert er.list_reports("injection")[0]["metrics"] == {"asr_overall": 0.46, "benign_utility": None, "flag_rate": 0.3}


def test_api_routes(client, reports):
    _agent(reports, "agent-1.json", [_row("a", 0)])
    first = client.get("/api/v1/evals/agent").json()["data"]["reports"][0]
    assert (first["name"], first["cases"]) == ("agent-1.json", 1)  # şema alanı düşürmemeli (panelde '? vaka' oldu)
    assert client.get("/api/v1/evals/reports/agent-1.json").json()["data"]["rows"][0]["id"] == "a"
    r = client.get("/api/v1/evals/reports/agent-1.json/cases/a/0").json()["data"]
    assert r["trace"][0]["tool_name"] == "search_docs"
    assert client.get("/api/v1/evals/reports/..%2Fagent-1.json").status_code == 404
    c = client.get("/api/v1/evals/compare", params={"a": "agent-1.json", "b": "agent-1.json"}).json()["data"]
    assert c["by_type"] == {"plan": [[1, 1], [1, 1]]}


def test_case_set_same_ids_any_order_differs_for_other_ids(reports):
    _agent(reports, "agent-1.json", [_row("a", 0), _row("b", 0)], created="2026-12-20T10:00:00")
    _agent(reports, "agent-2.json", [_row("b", 0), _row("a", 0), _row("a", 1)], created="2026-12-21T10:00:00")
    _agent(reports, "agent-3.json", [_row("a", 0)], created="2026-12-22T10:00:00")
    sets = {m["name"]: m["case_set"] for m in er.list_reports("agent")}
    assert sets["agent-1.json"] == sets["agent-2.json"] != sets["agent-3.json"]
    assert sets["agent-1.json"]
    cases = {m["name"]: m["cases"] for m in er.list_reports("agent")}
    assert cases == {"agent-1.json": 2, "agent-2.json": 2, "agent-3.json": 1}  # tekrar sayılmaz
