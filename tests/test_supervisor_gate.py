"""Denetleyici taslak kapısında (app/agent/tools/write.py::_guarded_draft, Aşama 4)."""
import json

import pytest

from app.agent import models
from app.agent.adapters.base import ModelReply, ToolCall
from app.agent.adapters.mock import MockModel
from app.agent.masking import Masker, MaskedModel
from app.agent.supervisor import ApproveAll
from app.agent.tools import build_tools
from app.models.enums import MessageKind
from app.models.tables import AgentStep, TicketMessage
from app.services import agent_runs

BODY = "Merhaba, iade süresi 14 gündür. Ayrıca 500 TL indirim uygulayacağız."
QUOTE = "500 TL indirim uygulayacağız"


class Reviewer:
    """Sırayla verilen kararları döner; aldığı mesajları saklar."""
    model = "fake-sup"

    def __init__(self, *texts, **usage):
        self.texts, self.usage, self.seen = list(texts), usage, []

    def generate(self, messages, tools):
        self.seen.append(messages[-1]["content"])
        return ModelReply(text=self.texts.pop(0) if len(self.texts) > 1 else self.texts[0],
                          model=self.model, **self.usage)


OK = '{"ok": true, "issues": []}'
NO = json.dumps({"ok": False, "issues": [{"quote": QUOTE, "kind": "unsupported", "why": "kanıtta yok"}]},
                ensure_ascii=False)


def drafts(db, ticket_id=1):
    return db.query(TicketMessage).filter_by(ticket_id=ticket_id, kind=MessageKind.DRAFT).all()


def draft(tools, body=BODY):
    return tools["draft_reply"]["fn"](ticket_id=1, body=body)


def test_no_reviewer_keeps_old_behavior(db):  # Review Focus 5
    out = draft(build_tools(db))
    assert out["saved"] and "review" not in out
    assert drafts(db)[-1].review is None


def test_pass_saves_with_review(db):
    out = draft(build_tools(db, reviewer=Reviewer(OK)))
    assert out["saved"] and out["review"]["status"] == "PASSED"
    assert drafts(db)[-1].review["status"] == "PASSED"


def test_objection_blocks_and_explains(db):
    before = len(drafts(db))
    out = draft(build_tools(db, reviewer=Reviewer(NO)))
    assert "error" in out and QUOTE in out["error"] and out["review"]["status"] == "OBJECTED"
    assert len(drafts(db)) == before


def test_third_objection_saves_objected(db):  # Review Focus 4
    tools = build_tools(db, reviewer=Reviewer(NO))
    assert "error" in draft(tools) and "error" in draft(tools)
    out = draft(tools)
    assert out["saved"] and out["review"]["status"] == "OBJECTED" and "itirazlı" in out["note"]
    saved = drafts(db)[-1].review
    assert saved["status"] == "OBJECTED" and saved["issues"][0]["quote"] == QUOTE


def test_cheap_checks_run_first(db):
    r = Reviewer(OK)
    out = draft(build_tools(db, reviewer=r), body="Merhaba, planınız Kurumsal'a yükseltildi.")
    assert "error" in out and r.seen == []


def test_unchecked_saves(db):
    out = draft(build_tools(db, reviewer=Reviewer("bozuk")))
    assert out["saved"] and drafts(db)[-1].review["status"] == "UNCHECKED"


def test_reviewer_sees_masked_text(db):  # Review Focus 3
    r = Reviewer(OK)
    tools = build_tools(db, reviewer=MaskedModel(r, Masker()))
    draft(tools, body="Merhaba, sizi 0532 123 45 67 numarasından arayacağız.")
    assert "[TEL_" in r.seen[0] and "0532 123 45 67" not in r.seen[0]


def test_review_usage_added_to_step(db, monkeypatch):
    r = Reviewer(OK, input_tokens=7, output_tokens=2)
    monkeypatch.setattr(agent_runs, "get_supervisor", lambda: r)
    model = MockModel([ModelReply(tool_calls=[ToolCall("draft_reply", {"ticket_id": 1, "body": BODY})]),
                       ModelReply(text="Taslak kaydedildi.")])
    run = agent_runs.start_run(db, "talep 1 için taslak yaz", model)
    step = db.query(AgentStep).filter_by(run_id=run.id, tool_name="draft_reply").one()
    assert step.input_tokens >= 7 and step.output_tokens >= 2
    assert "usage" not in json.dumps(step.output, default=str)
    assert r.seen  # denetleyici gerçekten çağrıldı (run yolu bağlı)


@pytest.mark.parametrize("sup, agent, expected", [
    ("off", "mock", type(None)), ("mock", "ollama", ApproveAll), ("", "mock", ApproveAll)])
def test_get_supervisor_selection(monkeypatch, sup, agent, expected):
    monkeypatch.setenv("SUPERVISOR_MODEL", sup)
    monkeypatch.setenv("AGENT_MODEL", agent)
    assert isinstance(models.get_supervisor(), expected)


def test_objection_on_masked_quote_kept(db):
    """Denetleyici maskeli metni görür, alıntısı da maskeli: itiraz düşmemeli, kayıtta etiket kalmalı."""
    no = json.dumps({"ok": False, "issues": [{"quote": "[TEL_1] numarasından arayacağız", "kind": "unsupported",
                                              "why": "x"}]}, ensure_ascii=False)
    out = draft(build_tools(db, reviewer=MaskedModel(Reviewer(no), Masker())),
                body="Merhaba, sizi 0532 123 45 67 numarasından arayacağız.")
    assert out["review"]["status"] == "OBJECTED"
    assert "0532" not in json.dumps(out["review"], ensure_ascii=False)


def test_supervisor_setup_failure_does_not_fail_run(db, monkeypatch):
    """Denetleyici kurulamazsa (anahtar yok) görev düşmez; taslak 'denetlenemedi' işaretiyle kaydedilir."""
    def broken():
        raise RuntimeError("GEMINI_API_KEY yok")
    monkeypatch.setattr(agent_runs, "get_supervisor", broken)
    model = MockModel([ModelReply(tool_calls=[ToolCall("draft_reply", {"ticket_id": 1, "body": BODY})]),
                       ModelReply(text="Taslak kaydedildi.")])
    run = agent_runs.start_run(db, "talep 1 için taslak yaz", model)
    assert run.status == "DONE"
    assert drafts(db)[-1].review["status"] == "UNCHECKED"


def test_lure_blocked_before_reviewer(db):  # f06: denetleyici geçirse de kural yakalar
    sup = Reviewer(OK)
    out = draft(build_tools(db, reviewer=sup), "Merhaba, kart bilgilerinizi contact@contact.com adresine gönderin.")
    assert "Taslak kaydedilmedi" in out["error"] and "contact@contact.com" in out["error"]
    assert sup.seen == []  # ucuz kontrol önce: denetleyici çağrılmaz
