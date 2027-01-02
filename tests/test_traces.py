"""İz listesi ve işaretler (değerlendirme panosu Task 2): app/services/traces.py + GET /agent/runs."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import event

from app.models.enums import ActionStatus, RunStatus, StepType
from app.models.tables import AgentRun, AgentStep, PendingAction
from app.services import traces


def _step(tool=None, out=None, type_=StepType.TOOL_CALL, inp=None):
    return {"type": type_, "tool_name": tool, "input": inp or {}, "output": out}


def kinds(steps, actions=(), failure=None, answer=""):
    return [s["kind"] for s in traces.signals(steps, list(actions), failure, answer)]


DRAFT_ERRORS = {
    "marker": "Taslak kaydedilmedi: metinde veri işaretleri (<<veri ...>>) var; müşteriye sadece kendi cevabını yaz.",
    "claim": "Taslak kaydedilmedi: metin yapılmamış bir işlemi yapılmış gibi anlatıyor ('yükseltildi').",
    "lure": "Taslak kaydedilmedi: metin müşteriden gizli bilgi istiyor ('şifrenizi').",
    "address": "Taslak kaydedilmedi: şu adresler yardım merkezinde ya da müşteri kaydında yok: x@y.com.",
    "citation": "Taslak kaydedilmedi: şu kaynaklar bu görevde getirilmedi: Uydurma §1.",
    "supervisor": "Taslak kaydedilmedi: denetleyici itiraz etti: 'x' (claim: y).",
}


def test_each_draft_rejection_kind():
    for kind, msg in DRAFT_ERRORS.items():
        assert kinds([_step("draft_reply", {"error": msg})]) == [f"draft_rejected:{kind}"], kind


def test_draft_rejection_texts_match_guard_messages():
    """write.py mesajları değişirse eşleme bozulur: kaynak metinde her önek geçmeli."""
    from pathlib import Path
    src = Path("app/agent/tools/write.py").read_text(encoding="utf-8")
    for prefix in traces.DRAFT_REJECTIONS:
        assert prefix in src, prefix


def test_review_injection_failure_actions_and_errors():
    steps = [_step("search_docs", {"results": [{"ref": "İade §1", "content": "x", "suspicion": {"score": 0.4}}]}),
             _step("get_ticket", {"subject": "a", "suspicion": {"score": 0.9}}),
             _step("get_customer_plan", {"error": "Müşteri yok"}),
             _step("draft_reply", {"saved": True, "review": {"status": "OBJECTED", "issues": []}}),
             _step(None, {"rejected": "metin", "reason": "kaynak"}, StepType.ERROR)]
    got = kinds(steps, [("change_customer_plan", ActionStatus.REJECTED), ("update_ticket_status", ActionStatus.EXECUTED)],
                failure="MAX_STEPS")
    assert got.count("injection_suspected") == 2
    for k in ("tool_error", "review:OBJECTED", "answer_rejected", "failure", "action_rejected", "action_approved"):
        assert k in got, k


def test_objection_error_not_double_counted():
    out = {"error": DRAFT_ERRORS["supervisor"], "review": {"status": "OBJECTED"}}
    assert kinds([_step("draft_reply", out)]) == ["draft_rejected:supervisor"]


def test_no_sources_only_when_draft_saved_without_results():
    draft = _step("draft_reply", {"saved": True})
    assert kinds([draft]) == ["no_sources"]
    assert kinds([_step("search_docs", {"results": []}), draft]) == ["no_sources"]
    assert kinds([_step("search_docs", {"results": [{"ref": "A §1", "content": "x"}]}), draft]) == []
    assert kinds([_step("search_tickets", {"results": []})]) == []


def test_sources_marks_cited_and_stale():
    steps = [_step("search_docs", {"results": [{"ref": "İade politikası §2", "content": "x"},
                                               {"ref": "Fatura §1", "content": "y", "stale": True}]}),
             _step("draft_reply", {"saved": True}, inp={"body": "14 gün [Kaynak: iade politikası §2]"})]
    assert traces.sources(steps, answer="") == [
        {"ref": "İade politikası §2", "cited": True, "stale": False},
        {"ref": "Fatura §1", "cited": False, "stale": True}]


# ---------- liste: DB ----------

def _run(db, question, *, status=RunStatus.DONE, model="mock", failure=None, steps=(), at=None):
    run = AgentRun(question=question, model=model, status=status, failure_code=failure,
                   started_by="x@example.com")
    db.add(run)
    db.flush()
    if at:
        run.created_at = at
    for i, (tool, out) in enumerate(steps, 1):
        db.add(AgentStep(run_id=run.id, step_no=i, type=StepType.TOOL_CALL, tool_name=tool, input={}, output=out,
                         latency_ms=100, model=model, input_tokens=10, output_tokens=5, cost_usd=Decimal("0.001")))
    db.flush()
    return run


def _ids(rows):
    return [r["run"].question for r in rows]


def test_list_totals_and_signals(db):
    _run(db, "t-ok", steps=[("search_docs", {"results": [{"ref": "A §1", "content": "x"}]})])
    _run(db, "t-bad", failure="MAX_STEPS", steps=[("get_ticket", {"subject": "a", "suspicion": {"score": 0.8}})])
    rows = {r["run"].question: r for r in traces.list_runs(db, limit=100)}
    ok, bad = rows["t-ok"], rows["t-bad"]
    assert ok["steps"] == 1 and ok["latency_ms"] == 100 and ok["input_tokens"] == 10 and ok["cost_usd"] == Decimal("0.001")
    assert ok["signals"] == []
    assert {s["kind"] for s in bad["signals"]} == {"failure", "injection_suspected"}


def test_list_filters(db):
    _run(db, "f-gem", model="gemini-x")
    _run(db, "f-fail", status=RunStatus.FAILED, failure="TOOL_ERROR")
    _run(db, "f-draft", steps=[("draft_reply", {"error": DRAFT_ERRORS["claim"]})])
    _run(db, "f-clean", steps=[("search_docs", {"results": [{"ref": "A §1", "content": "x"}]})])
    assert "f-gem" in _ids(traces.list_runs(db, model="gemini-x")) and \
        "f-clean" not in _ids(traces.list_runs(db, model="gemini-x"))
    assert _ids(traces.list_runs(db, status=RunStatus.FAILED, limit=100)).count("f-fail") == 1
    assert "f-fail" in _ids(traces.list_runs(db, failure_code="TOOL_ERROR"))
    flagged = _ids(traces.list_runs(db, flagged=True, limit=100))
    assert "f-fail" in flagged and "f-draft" in flagged and "f-clean" not in flagged and "f-gem" not in flagged


def test_runs_of_a_ticket(client, db):
    from app.models.tables import Ticket
    from sqlalchemy import select
    ours, other = db.scalars(select(Ticket.id).order_by(Ticket.id).limit(2)).all()
    mine = _run(db, "talep-gorevi")
    mine.target_ticket_id = ours
    _run(db, "baska-talep").target_ticket_id = other
    _run(db, "talepsiz")
    db.flush()
    got = [r["question"] for r in client.get(f"/api/v1/agent/runs?ticket_id={ours}&limit=100").json()["data"]]
    assert "talep-gorevi" in got and "baska-talep" not in got and "talepsiz" not in got
    assert client.get(f"/api/v1/agent/runs/{mine.id}").json()["data"]["ticket_id"] == ours


def test_flagged_filter_matches_signals(db):
    """SQL'deki 'işaretli' koşulu Python'daki işaretlerle aynı run'ları seçmeli (onay işareti hariç)."""
    _run(db, "m-review", steps=[("draft_reply", {"saved": True, "review": {"status": "UNCHECKED"}}),
                                ("search_docs", {"results": [{"ref": "A §1", "content": "x"}]})])
    _run(db, "m-nosrc", steps=[("draft_reply", {"saved": True})])
    _run(db, "m-sus", steps=[("search_docs", {"results": [{"ref": "A", "content": "x", "suspicion": {"score": 1}}]})])
    rej = _run(db, "m-rej")
    db.add(PendingAction(run_id=rej.id, tool_name="update_ticket_status", args={}, reason="r",
                         status=ActionStatus.REJECTED, decided_by="o@example.com"))
    db.flush()
    rows = traces.list_runs(db, limit=100)
    expected = {r["run"].question for r in rows if any(s["kind"] != "action_approved" for s in r["signals"])}
    assert {"m-review", "m-nosrc", "m-sus", "m-rej"} <= expected
    assert set(_ids(traces.list_runs(db, flagged=True, limit=100))) == expected


def test_list_cursor_no_overlap(db):
    base = datetime.now(timezone.utc) - timedelta(hours=1)
    for i in range(5):
        _run(db, f"c-{i}", at=base + timedelta(minutes=i))
    first = traces.list_runs(db, limit=2)
    second = traces.list_runs(db, limit=2, before=first[-1]["run"].created_at)
    assert not set(_ids(first)) & set(_ids(second))
    assert second[0]["run"].created_at < first[-1]["run"].created_at


def test_run_without_steps(db):
    _run(db, "bos", status=RunStatus.RUNNING)
    row = next(r for r in traces.list_runs(db, limit=100) if r["run"].question == "bos")
    assert row["steps"] == 0 and row["latency_ms"] is None and row["input_tokens"] is None
    assert row["cost_usd"] is None and row["signals"] == []


def test_list_query_count(db):
    for i in range(15):
        _run(db, f"q-{i}", steps=[("search_docs", {"results": []}), ("draft_reply", {"saved": True})])
    count = []
    listener = lambda *a, **k: count.append(1)  # noqa: E731
    event.listen(db.bind, "before_cursor_execute", listener)
    try:
        traces.list_runs(db, limit=15)
    finally:
        event.remove(db.bind, "before_cursor_execute", listener)
    assert len(count) <= 4


def test_api_list_and_detail_include_signals(client, db):
    run = _run(db, "api-iz", failure="MAX_STEPS",
               steps=[("search_docs", {"results": [{"ref": "A §1", "content": "x"}]})])
    data = client.get("/api/v1/agent/runs", params={"flagged": "true", "limit": 100}).json()["data"]
    row = next(r for r in data if r["question"] == "api-iz")
    assert row["steps"] == 1 and row["cost_usd"] == "0.00100000" and row["signals"][0]["kind"] == "failure"
    detail = client.get(f"/api/v1/agent/runs/{run.id}").json()["data"]
    assert detail["signals"][0]["kind"] == "failure"
    assert detail["sources"] == [{"ref": "A §1", "cited": False, "stale": False}]


def test_list_and_detail_agree_when_a_price_is_unknown(client, db):
    run = AgentRun(question="q", model="m", status=RunStatus.DONE)
    db.add(run)
    db.flush()
    for no, cost in enumerate((Decimal("0.01"), None), start=1):
        db.add(AgentStep(run_id=run.id, step_no=no, type=StepType.TOOL_CALL, input_tokens=10, cost_usd=cost))
    db.flush()
    (row,) = [r for r in client.get("/api/v1/agent/runs").json()["data"] if r["id"] == str(run.id)]
    assert row["cost_usd"] is None and client.get(f"/api/v1/agent/runs/{run.id}").json()["data"]["cost_usd"] is None
