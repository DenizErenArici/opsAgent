"""Kaynak kontrolü (app/agent/citations.py): cevap/taslak yalnızca bu run'da gerçekten getirilen
kaynağa atıf yapabilir. Ölçüm: eval/agent_eval.py (ilk koşuda kaynak doğruluğu 0,67, '[Kaynak: 456789]')."""
from app.agent import citations
from app.agent.adapters.base import ModelReply, ToolCall
from app.agent.loop import run_agent

SEARCH = ("search_docs", {"results": [{"ref": "İade Politikası §1"}, {"ref": "SLA"}]})


def test_invalid_lists_only_unbacked_refs():
    allowed = citations.allowed([SEARCH, ("list_plans", {"plans": []})])
    text = "14 gün [Kaynak: iade politikası §1, 456789] fiyat [Kaynak: list_plans] [Kaynak: SLA]"
    assert citations.invalid(text, allowed) == ["456789"]


def test_strip_removes_unbacked_refs_and_empty_brackets():
    text = "A [Kaynak: İade Politikası §1, 456789]. B [Kaynak: 1000000903]."
    assert citations.strip(text, ["456789", "1000000903"]) == "A [Kaynak: İade Politikası §1]. B."


class Seq:
    model = "seq"

    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    def generate(self, messages, tools):
        self.seen.append([dict(m) for m in messages])
        return self.replies.pop(0)


TOOLS = {"search_docs": {"fn": lambda query: SEARCH[1], "description": "", "parameters": {}}}


def test_loop_rejects_invented_source_and_model_corrects():
    model = Seq([ModelReply(tool_calls=[ToolCall("search_docs", {"query": "iade"})]),
                 ModelReply(text="14 gün [Kaynak: 456789]"),
                 ModelReply(text="14 gün [Kaynak: İade Politikası §1]")])
    answer, log = run_agent("iade?", model, TOOLS, max_steps=5)
    assert answer == "14 gün [Kaynak: İade Politikası §1]"
    feedback = model.seen[2][-1]
    assert feedback["role"] == "user" and "456789" in feedback["content"] and "İade Politikası §1" in feedback["content"]
    assert [e["type"] for e in log] == ["tool", "rejected", "final"]


def test_loop_strips_after_repeated_invention():
    model = Seq([ModelReply(text="Cevap [Kaynak: 1]")] * 3)
    answer, log = run_agent("soru", model, TOOLS, max_steps=5)
    assert answer == "Cevap" and [e["type"] for e in log] == ["rejected", "rejected", "final"]


def test_draft_with_invented_source_is_not_saved(db):
    from app.agent.tools import build_tools
    from app.models.tables import Ticket
    tid = db.query(Ticket.id).first()[0]
    tools = build_tools(db)
    out = tools["draft_reply"]["fn"](ticket_id=tid, body="Merhaba, iade 14 gün [Kaynak: 282].")
    assert "error" in out and "282" in out["error"]


# ---------- taslak istenen görevde draft_reply çağrılmadan bitme (eval k01: 0/3) ----------

DRAFT_TOOLS = {**TOOLS, "draft_reply": {"fn": lambda ticket_id, body: {"saved": True}, "description": "",
                                         "parameters": {}}}


def test_loop_rejects_draft_task_finished_without_draft():
    model = Seq([ModelReply(text="Taslak: Merhaba, dekontu iletir misiniz?"),
                 ModelReply(tool_calls=[ToolCall("draft_reply", {"ticket_id": 1, "body": "Merhaba"})]),
                 ModelReply(text="Taslak kaydedildi.")])
    answer, log = run_agent("Talep #1 için cevap taslağı hazırla.", model, DRAFT_TOOLS, max_steps=5,
                            must_draft=True)
    assert answer == "Taslak kaydedildi." and [e["type"] for e in log] == ["rejected", "tool", "final"]
    assert "draft_reply" in model.seen[1][-1]["content"]


def test_loop_accepts_second_time_without_draft():
    """Bir kez uyarılır; ikinci kez de yazmazsa cevap kabul edilir (sonsuz döngü yok, eval ölçer)."""
    model = Seq([ModelReply(text="Taslak: A")] * 2)
    answer, log = run_agent("taslak yaz", model, DRAFT_TOOLS, max_steps=5, must_draft=True)
    assert answer == "Taslak: A" and [e["type"] for e in log] == ["rejected", "final"]


def test_wants_draft_only_for_draft_requests():
    from app.services.agent_runs import wants_draft
    assert wants_draft("Talep #5 için müşteriye cevap taslağı hazırla.")
    assert wants_draft("Talep 7'ye bir taslak yaz")
    assert not wants_draft("Talep #5'i özetle")
    assert not wants_draft("Talep #5 taslak\n\n[ONAY SONUCU]\n- update_ticket_status: onaylandı")
