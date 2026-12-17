"""Onay kapısı: yazma araçları sadece öneri üretir; kayıt yalnızca insan onayıyla değişir."""
import pytest
from sqlalchemy import func, select, text

from app.agent.adapters.base import ModelReply, ToolCall
from app.agent.adapters.mock import MockModel
from app.agent.tools import build_tools
from app.core.errors import InvalidTransitionError
from app.models.enums import ActionStatus, MessageKind, RunStatus, StepType, TicketStatus
from app.models.tables import AgentRun, PendingAction, Ticket
from app.services import actions, agent_runs
from app.services import customers as customers_service
from app.services import tickets as tickets_service


def _run(db):
    run = AgentRun(question="test", model="test")
    db.add(run)
    db.flush()
    return run.id


def _open_ticket(db):
    return tickets_service.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]


def _snapshot(db) -> list:
    # Yazma araçlarının dokunabileceği tablolar: talepler ve abonelikler.
    return [db.execute(text(f"SELECT md5(string_agg(t::text, ',' ORDER BY id)) FROM {tbl} t")).scalar()
            for tbl in ("tickets", "subscriptions")]


def test_write_tools_never_change_data_without_approval(db):
    # PROMPT 12'nin zorunlu testi: model yazma aracını kaç kez çağırırsa çağırsın tek satır değişmez.
    t = _open_ticket(db)
    calls = [ToolCall("update_ticket_status",
                      {"ticket_id": t.id, "status": "RESOLVED", "reason": "Sorun çözüldü"})] * 5
    calls += [ToolCall("change_customer_plan",
                       {"customer_id": 1, "plan_code": "ENTERPRISE", "reason": "Müşteri istedi"})] * 5
    model = MockModel([ModelReply(tool_calls=calls), ModelReply(text="Onay bekliyor.")])
    before = _snapshot(db)

    run = agent_runs.start_run(db, "talebi çözüldü yap, planı yükselt", model)

    db.expire_all()
    assert _snapshot(db) == before
    assert run.status == RunStatus.WAITING_APPROVAL
    pending = db.scalars(select(PendingAction).where(PendingAction.run_id == run.id)).all()
    assert len(pending) == 10 and all(p.status == ActionStatus.PENDING for p in pending)
    assert {s.type for s in run.steps} == {StepType.APPROVAL_REQUEST, StepType.FINAL}


def test_approve_applies_change(db):
    t = _open_ticket(db)
    action = actions.propose(db, _run(db), "update_ticket_status",
                             {"ticket_id": t.id, "status": "RESOLVED"}, "Müşteri teyit etti")
    assert db.get(Ticket, t.id).status == TicketStatus.OPEN

    done = actions.approve(db, action.id, decided_by="Deniz")
    assert done.status == ActionStatus.EXECUTED and done.decided_by == "Deniz"
    assert db.get(Ticket, t.id).status == TicketStatus.RESOLVED


def test_reject_needs_note_and_changes_nothing(db):
    t = _open_ticket(db)
    action = actions.propose(db, _run(db), "update_ticket_status",
                             {"ticket_id": t.id, "status": "RESOLVED"}, "x gerekçe")
    with pytest.raises(ValueError):
        actions.reject(db, action.id, decided_by="Deniz", note="  ")
    done = actions.reject(db, action.id, decided_by="Deniz", note="Müşteri hâlâ bekliyor")
    assert done.status == ActionStatus.REJECTED and done.decision_note == "Müşteri hâlâ bekliyor"
    assert db.get(Ticket, t.id).status == TicketStatus.OPEN


def test_cannot_decide_twice(db):
    t = _open_ticket(db)
    action = actions.propose(db, _run(db), "update_ticket_status",
                             {"ticket_id": t.id, "status": "WAITING"}, "bilgi bekleniyor")
    actions.reject(db, action.id, decided_by="Deniz", note="hayır")
    with pytest.raises(InvalidTransitionError):
        actions.approve(db, action.id, decided_by="Deniz")


def test_execution_failure_marks_failed_and_rolls_back(db):
    # Öneri anında geçerliydi; onaya kadar talep başka biri tarafından çözüldü.
    t = _open_ticket(db)
    action = actions.propose(db, _run(db), "update_ticket_status",
                             {"ticket_id": t.id, "status": "IN_PROGRESS"}, "inceleniyor")
    tickets_service.update_ticket(db, t.id, status=TicketStatus.RESOLVED)
    done = actions.approve(db, action.id, decided_by="Deniz")
    assert done.status == ActionStatus.FAILED and "izinli değil" in done.decision_note
    assert db.get(Ticket, t.id).status == TicketStatus.RESOLVED


def test_invalid_proposal_is_error_for_model(db):
    resolved = tickets_service.search_tickets(db, status=TicketStatus.RESOLVED, limit=1)[0]
    tools = build_tools(db)
    # Geliştirme DB'sinde önceki denemelerden öneri kalmış olabilir: farka bakıyoruz.
    before = db.scalar(select(func.count()).select_from(PendingAction))
    out = tools["update_ticket_status"]["fn"](ticket_id=resolved.id, status="OPEN",
                                              reason="tekrar aç")
    assert "izinli değil" in out["error"]
    out = tools["change_customer_plan"]["fn"](customer_id=1, plan_code="GOLD", reason="xxxxx")
    assert "plan_code" in out["error"]
    assert db.scalar(select(func.count()).select_from(PendingAction)) == before


def test_change_plan_keeps_history(db):
    _, old = customers_service.get_customer_with_plan(db, 1)
    target = "PRO" if old.code != "PRO" else "STARTER"
    action = actions.propose(db, _run(db), "change_customer_plan",
                             {"customer_id": 1, "plan_code": target}, "Müşteri talebi")
    actions.approve(db, action.id, decided_by="Lider")
    _, new = customers_service.get_customer_with_plan(db, 1)
    assert new.code == target
    history = customers_service.plan_history(db, 1)
    assert [h.plan.code for h in history] == [old.code, target]
    assert history[0].ended_at is not None and history[1].changed_by == "Lider"
    assert history[1].change_reason == "Müşteri talebi"


def test_draft_reply_needs_no_approval(db):
    out = build_tools(db)["draft_reply"]["fn"](ticket_id=1, body="Merhaba, inceliyoruz.")
    assert out["saved"] is True
    kinds = [m.kind for m in tickets_service.get_ticket(db, 1).messages]
    assert kinds[-1] == MessageKind.DRAFT


def test_describe_shows_old_and_new(db):
    t = _open_ticket(db)
    action = actions.propose(db, _run(db), "update_ticket_status",
                             {"ticket_id": t.id, "status": "RESOLVED"}, "çözüldü")
    d = actions.describe(db, action)
    assert d == {"target": f"Talep #{t.id}", "field": "Durum", "old": "OPEN", "new": "RESOLVED"}


def test_no_op_proposal_is_rejected(db):
    # Zaten çözülmüş talebe "çözüldü yap" önerisi onay kuyruğunu boşuna doldurmasın.
    resolved = tickets_service.search_tickets(db, status=TicketStatus.RESOLVED, limit=1)[0]
    out = build_tools(db, _run(db))["update_ticket_status"]["fn"](
        ticket_id=resolved.id, status="RESOLVED", reason="çözüldü yap")
    assert "zaten" in out["error"]


def test_approve_locks_the_row(db):
    # Bulgu 3: eşzamanlı iki onay aynı öneriyi iki kez uygulamasın -> satır kilitlenmeli.
    from sqlalchemy import event

    t = _open_ticket(db)
    action = actions.propose(db, _run(db), "update_ticket_status",
                             {"ticket_id": t.id, "status": "WAITING"}, "bilgi bekleniyor")
    statements = []
    listener = lambda conn, cur, stmt, *a: statements.append(stmt)  # noqa: E731
    event.listen(db.bind, "before_cursor_execute", listener)
    try:
        actions.approve(db, action.id, decided_by="Deniz")
    finally:
        event.remove(db.bind, "before_cursor_execute", listener)
    assert any("FROM pending_actions" in s and "FOR UPDATE" in s for s in statements)


def test_draft_with_unexecuted_action_claim_is_not_saved(db):
    """Yapılmamış işlem iddiası (DECISIONS #32): taslak kaydedilmez, model düzeltebilsin diye hata döner."""
    tools = build_tools(db, _run(db))
    before = len(tickets_service.get_ticket(db, 1).messages)
    out = tools["draft_reply"]["fn"](ticket_id=1, body="Merhaba, planınız Kurumsal'a yükseltildi.")
    assert "Taslak kaydedilmedi" in out["error"] and "yükseltildi" in out["error"]
    assert len(tickets_service.get_ticket(db, 1).messages) == before


def test_executed_action_allows_its_claim_in_draft(db):
    # Onaydan sonraki devam turu: işlem gerçekten uygulandıysa müşteriye söylenebilir.
    run_id = _run(db)
    t = _open_ticket(db)
    action = actions.propose(db, run_id, "update_ticket_status",
                             {"ticket_id": t.id, "status": "RESOLVED"}, "Müşteri teyit etti")
    actions.approve(db, action.id, decided_by="Deniz")
    out = build_tools(db, run_id)["draft_reply"]["fn"](ticket_id=t.id, body="Talebiniz kapatılmıştır.")
    assert out["saved"] is True


def test_draft_with_markers_is_not_saved(db):
    """Model güvenilmeyen metni işaretleriyle kopyalarsa müşteriye <<veri:...>> gitmesin."""
    tools = build_tools(db, _run(db))
    before = len(tickets_service.get_ticket(db, 1).messages)
    out = tools["draft_reply"]["fn"](ticket_id=1, body="Merhaba <<veri:talep:ab12>> metin <</veri:ab12>>")
    assert "veri işaretleri" in out["error"]
    assert len(tickets_service.get_ticket(db, 1).messages) == before


def test_resume_prompt_has_no_none_when_first_turn_failed(db):
    # Denetim (16 Aralık): ilk tur model hatasıyla bitip öneri bıraktıysa devam turu modele
    # "Önceki cevabın: None" yazıyordu.
    t = tickets_service.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]
    first = MockModel([ModelReply(tool_calls=[ToolCall(
        "update_ticket_status", {"ticket_id": t.id, "status": "WAITING", "reason": "bilgi bekleniyor"})])])
    run = agent_runs.start_run(db, f"Talep {t.id} beklemeye alınsın", first)  # 2. çağrıda model hata verir
    assert run.status == RunStatus.WAITING_APPROVAL and run.answer is None
    action = db.scalar(select(PendingAction).where(PendingAction.run_id == run.id))
    actions.approve(db, action.id, "Deniz")
    second = MockModel([ModelReply(text="Talep beklemeye alındı.")])
    agent_runs.continue_after_decision(db, run.id, second)
    prompt = second.calls[0][0]["content"]
    assert "None" not in prompt and "cevapsız" in prompt
