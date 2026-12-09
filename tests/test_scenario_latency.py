"""MOCK_LATENCY_MS: yük testinde mock, gerçek model kadar sürsün (kuyruk gerçekçi dolsun)."""
import time

from app.agent.adapters.scenario import ScenarioModel

MSG = [{"role": "user", "content": "açık talepleri listele"}]


def test_latency_is_applied():
    t = time.perf_counter()
    ScenarioModel(latency_ms=50).generate(MSG, [])
    assert time.perf_counter() - t >= 0.05


def test_default_is_instant(monkeypatch):
    monkeypatch.delenv("MOCK_LATENCY_MS", raising=False)
    t = time.perf_counter()
    ScenarioModel().generate(MSG, [])
    assert time.perf_counter() - t < 0.02


def test_env_sets_latency(monkeypatch):
    monkeypatch.setenv("MOCK_LATENCY_MS", "30")
    assert ScenarioModel().latency_ms == 30
