"""Yedekleme (FallbackModel): ilki hata → sıradaki; düşen model run'da tekrar denenmez."""
import pytest

from app.agent.adapters.base import ModelReply, ToolCall
from app.agent.adapters.fallback import FallbackModel
from app.agent.adapters.mock import MockModel
from app.models.enums import RunStatus, StepType
from app.services import agent_runs


class Broken:
    model = "gemini-test"

    def __init__(self):
        self.calls = 0

    def generate(self, messages, tools):
        self.calls += 1
        raise RuntimeError("429 RESOURCE_EXHAUSTED")


class Local(MockModel):
    model = "qwen-test"


def test_first_fails_second_answers_and_reply_names_it():
    fb = FallbackModel([Broken(), Local([ModelReply(text="tamam")])])
    reply = fb.generate([{"role": "user", "content": "x"}], [])
    assert reply.text == "tamam"
    assert reply.model == "qwen-test"
    assert fb.model == "gemini-test,qwen-test"


def test_failed_model_is_not_retried_in_same_run():
    broken = Broken()
    fb = FallbackModel([broken, Local([ModelReply(text="a"), ModelReply(text="b")])])
    fb.generate([], [])
    fb.generate([], [])
    assert broken.calls == 1


def test_first_model_used_when_healthy():
    fb = FallbackModel([Local([ModelReply(text="ilk")]), Broken()])
    assert fb.generate([], []).text == "ilk"


def test_all_fail_raises_with_every_error():
    fb = FallbackModel([Broken(), Broken()])
    with pytest.raises(RuntimeError, match="tüm modeller") as e:
        fb.generate([], [])
    assert str(e.value).count("429") == 2


def test_steps_record_answering_model(db):
    fb = FallbackModel([Broken(), Local([
        ModelReply(tool_calls=[ToolCall("list_plans", {})]),
        ModelReply(text="planlar şunlar"),
    ])])
    run = agent_runs.start_run(db, "planlar neler", fb)
    assert run.status == RunStatus.DONE
    assert run.model == "gemini-test,qwen-test"
    assert [st.model for st in run.steps] == ["qwen-test", "qwen-test"]


def test_single_model_steps_record_its_name(db):
    run = agent_runs.start_run(db, "x", Local([ModelReply(text="tamam")]))
    assert run.steps[0].model == "qwen-test"


def test_fallback_all_fail_marks_run_failed(db):
    run = agent_runs.start_run(db, "x", FallbackModel([Broken(), Broken()]))
    assert run.status == RunStatus.FAILED
    assert run.steps[-1].type == StepType.ERROR
    assert "tüm modeller" in run.steps[-1].output["error"]


def test_get_model_parses_order(monkeypatch):
    from app.agent import models

    monkeypatch.setenv("AGENT_MODEL", "mock, ollama")
    m = models.get_model()
    assert isinstance(m, FallbackModel)
    assert [type(x).__name__ for x in m.models] == ["ScenarioModel", "OllamaModel"]


def test_get_model_rejects_unknown_name(monkeypatch):
    # Yazım hatası sessizce mock'a düşmesin (canlıda sahte cevap verirdi).
    from app.agent import models

    monkeypatch.setenv("AGENT_MODEL", "gemni")
    with pytest.raises(ValueError, match="gemni"):
        models.get_model()


def test_long_model_names_fit(db):
    # Bulgu: Hugging Face'ten çekilen Ollama modelleri uzun adlı; birleşik ad 64'ü aşıyordu.
    class LongLocal(MockModel):
        model = "hf.co/unsloth/Qwen3-8B-GGUF:Q4_K_M"

    class LongBroken(Broken):
        model = "gemini-2.5-flash-lite-preview-09-2025"

    fb = FallbackModel([LongBroken(), LongLocal([ModelReply(text="tamam")])])
    run = agent_runs.start_run(db, "x", fb)
    db.flush()
    assert len(run.model) > 64 and run.status == RunStatus.DONE
