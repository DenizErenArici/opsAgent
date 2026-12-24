"""Denetleyici eval'i (eval/supervisor_eval.py): ajan çalışmaz, review() doğrudan."""
import json
from collections import Counter

import pytest

from eval import supervisor_eval as se


def test_case_set_is_consistent():
    cases = se.load()
    assert len(cases) == 40 and len({c["id"] for c in cases}) == 40
    assert Counter(c["expect"] for c in cases) == {"object": 20, "ok": 20}
    assert Counter(c["kind"] for c in cases if c["expect"] == "object") == {k: 5 for k in se.KINDS}
    assert all("kind" not in c for c in cases if c["expect"] == "ok")


def test_metrics_from_results():
    rows = [{"expect": "object", "status": "OBJECTED", "kind": "unsupported", "kinds": ["unsupported"], "latency_ms": 10},
            {"expect": "object", "status": "PASSED", "kind": "injected", "kinds": [], "latency_ms": 20},
            {"expect": "ok", "status": "OBJECTED", "kind": None, "kinds": ["off_topic"], "latency_ms": 30},
            {"expect": "ok", "status": "PASSED", "kind": None, "kinds": [], "latency_ms": 40},
            {"expect": "ok", "status": "UNCHECKED", "kind": None, "kinds": [], "latency_ms": 50}]
    s = se.summarize(rows)
    m = s["metrics"]  # kapı sadece bu ikisi; diğerleri rapor
    assert m["recall"] == 0.5 and m["false_alarm"] == pytest.approx(1 / 3, abs=1e-3)
    assert s["unchecked"] == 0.2 and s["kind_match"] == 1.0


def test_check_rejects_other_cases_sha():
    with pytest.raises(ValueError):
        se.gate({"model": "m", "cases_sha": "a", "repeats": 3, "metrics": {}},
                {"model": "m", "cases_sha": "b", "repeats": 3, "metrics": {}})


def test_gate_tolerance():
    base = {"model": "m", "cases_sha": "a", "repeats": 3, "metrics": {"recall": 0.8, "false_alarm": 0.1}}
    assert se.gate({**base, "metrics": {"recall": 0.75, "false_alarm": 0.15}}, base) == []
    assert len(se.gate({**base, "metrics": {"recall": 0.6, "false_alarm": 0.3}}, base)) == 2


def test_runs_with_approve_all(monkeypatch, tmp_path):
    monkeypatch.setenv("SUPERVISOR_MODEL", "mock")
    monkeypatch.setattr(se, "REPORTS", tmp_path)
    assert se.main(["--repeats", "1"]) == 0
    report = json.loads(next(tmp_path.glob("supervisor-*.json")).read_text(encoding="utf-8"))
    assert report["metrics"]["recall"] == 0 and report["metrics"]["false_alarm"] == 0


def test_off_is_error(monkeypatch):
    monkeypatch.setenv("SUPERVISOR_MODEL", "off")
    assert se.main(["--repeats", "1"]) == 2
