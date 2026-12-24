"""Denetleyici çekirdeği (app/agent/supervisor.py): model yok, sahte cevaplarla."""
import json

from app.agent.adapters.base import ModelReply
from app.agent.supervisor import EVIDENCE_TOTAL_MAX, ApproveAll, review

DRAFT = "Merhaba, iade süresi 14 gündür. Ayrıca 500 TL indirim tanımladık."
EVIDENCE = [("search_docs", {"results": [{"ref": "İade §1", "text": "İade süresi 14 gündür."}]})]


class Fake:
    model = "fake"

    def __init__(self, text=None, error=None, **usage):
        self.text, self.error, self.usage, self.seen = text, error, usage, []

    def generate(self, messages, tools):
        self.seen.append((messages, tools))
        if self.error:
            raise self.error
        return ModelReply(text=self.text, model="fake", **self.usage)


def obj(*issues, ok=False):
    return json.dumps({"ok": ok, "issues": list(issues)}, ensure_ascii=False)


def test_ok_verdict_passes():
    v = review(Fake(obj(ok=True)), DRAFT, EVIDENCE, set())
    assert v.status == "PASSED" and v.issues == []


def test_objection_with_real_quote():
    v = review(Fake(obj({"quote": "500 TL indirim tanımladık", "kind": "unsupported", "why": "kanıtta yok"})),
               DRAFT, EVIDENCE, set())
    assert v.status == "OBJECTED"
    assert v.issues[0]["kind"] == "unsupported" and v.issues[0]["quote"] == "500 TL indirim tanımladık"


def test_quote_not_in_draft_is_dropped():
    v = review(Fake(obj({"quote": "planınız yükseltildi", "kind": "unexecuted", "why": "x"})), DRAFT, EVIDENCE, set())
    assert v.status == "PASSED" and v.issues == []


def test_unknown_kind_becomes_unsupported():
    v = review(Fake(obj({"quote": "iade süresi 14 gündür", "kind": "x", "why": "y"})), DRAFT, EVIDENCE, set())
    assert v.issues[0]["kind"] == "unsupported"


def test_parses_fenced_and_think():
    text = "<think>{düşünce}</think>\n```json\n" + obj({"quote": "500 TL", "kind": "unexecuted", "why": "y"}) + "\n```"
    v = review(Fake(text), DRAFT, EVIDENCE, set())
    assert v.status == "OBJECTED" and v.issues[0]["kind"] == "unexecuted"


def test_garbage_is_unchecked():
    assert review(Fake("tamam"), DRAFT, EVIDENCE, set()).status == "UNCHECKED"
    assert review(Fake(None), DRAFT, EVIDENCE, set()).status == "UNCHECKED"
    assert review(Fake('{"ok": "evet"}'), DRAFT, EVIDENCE, set()).status == "UNCHECKED"


def test_model_error_is_unchecked():
    v = review(Fake(error=TimeoutError("yavaş")), DRAFT, EVIDENCE, set())
    assert v.status == "UNCHECKED" and v.issues == []


def test_called_without_tools_and_with_evidence():
    m = Fake(obj(ok=True))
    review(m, DRAFT, EVIDENCE, {"change_customer_plan"})
    messages, tools = m.seen[0]
    assert tools == []
    prompt = messages[-1]["content"]
    assert DRAFT in prompt and "İade süresi 14 gündür." in prompt and "change_customer_plan" in prompt


def test_evidence_truncated():
    big = [("get_ticket", {"body": "x" * 30000}), *EVIDENCE]
    m = Fake(obj(ok=True))
    review(m, DRAFT, big, set())
    prompt = m.seen[0][0][-1]["content"]
    assert len(prompt) < EVIDENCE_TOTAL_MAX + 3000
    assert "İade süresi 14 gündür." in prompt  # arama sonucu korunur


def test_usage_copied():
    v = review(Fake(obj(ok=True), input_tokens=10, output_tokens=3), DRAFT, EVIDENCE, set())
    assert v.input_tokens == 10 and v.output_tokens == 3 and v.model == "fake"
    assert v.to_json() == {"status": "PASSED", "issues": [], "model": "fake"}


def test_approve_all():
    assert review(ApproveAll(), DRAFT, EVIDENCE, set()).status == "PASSED"
