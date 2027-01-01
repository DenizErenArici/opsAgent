"""Mail iletme (DECISIONS #78): mail talep olur, ajan kural seçip not yazar, insan onaylar, worker bir kez gönderir."""
import json
import smtplib
import uuid
from contextlib import contextmanager

import pytest
from sqlalchemy import func, select, text

from app.agent.adapters.base import ModelReply
from app.agent.adapters.mock import MockModel
from app.agent.tools import build_tools
from app.core.errors import ForbiddenError
from app.core.tenancy import set_tenant
from app.models.enums import ActionStatus, MessageKind, RunStatus, TicketChannel
from app.models.tables import AgentRun, AuditEvent, Customer, MailRule, PendingAction, Ticket, TicketMessage
from app.services import actions, agent_runs, external_actions, mail_intake, mail_rules

NOTE = "Müşteri eylül faturasının iki kez çekildiğini söylüyor, iade istiyor. Acil değil."
BODY = "Merhaba,\n\nEylül faturam iki kez çekilmiş.  Bakabilir misiniz?\nhttps://kotu.example/odeme\n"


@pytest.fixture
def rule(db):
    return mail_rules.save_rule(db, None, name="Muhasebe", description="Fatura ve ödeme mailleri",
                                recipients=["Muhasebe@example.com"], cc=["mudur@example.com"])


def _mail(**kw):
    return mail_intake.MailIn(**{"sender": "ayse@firma.example", "sender_name": "Ayşe Demir",
                                 "subject": "Çift çekim", "body": BODY, **kw})


@pytest.fixture
def mail(db, rule):
    ticket, run = mail_intake.receive(db, _mail())
    return ticket, run


def _tool(db, run, task=mail_intake.FORWARD_TASK, **kw):
    return build_tools(db, run.id, target_ticket_id=run.target_ticket_id, task=task, **kw).get("forward_mail")


def _propose(db, mail, **kw):
    ticket, run = mail
    tools = build_tools(db, run.id, target_ticket_id=run.target_ticket_id, task=mail_intake.FORWARD_TASK)
    tools["get_ticket"]["fn"](ticket_id=ticket.id)
    return tools["forward_mail"]["fn"](**{"ticket_id": ticket.id, "rule": "Muhasebe", "note": NOTE,
                                   "reason": "Fatura konusu", **kw})


def _action(db, out) -> PendingAction:
    return db.get(PendingAction, uuid.UUID(out["pending_action_id"]))


@pytest.fixture
def approved(db, mail):
    return actions.approve(db, _action(db, _propose(db, mail)).id, "onay@example.com")


def _send(db, a):
    external_actions.execute(db, {"action_id": str(a.id)})
    db.refresh(a)
    return a


# ---------- Gelen mail ----------

def test_mail_opens_ticket_and_starts_agent(db, mail):
    ticket, run = mail
    assert (ticket.channel, ticket.subject, ticket.body) == (TicketChannel.MAIL, "Çift çekim", BODY)
    assert db.get(Customer, ticket.customer_id).email == "ayse@firma.example"
    assert run.target_ticket_id == ticket.id and run.started_by == agent_runs.MAIL and "iletme kuralını" in run.question


def test_known_sender_keeps_customer(db, rule):
    known = db.scalars(select(Customer).limit(1)).one()
    ticket, _ = mail_intake.receive(db, _mail(sender=known.email.upper()))
    assert ticket.customer_id == known.id


def test_same_message_id_does_not_open_second_ticket(db, rule):
    first, _ = mail_intake.receive(db, _mail(message_id="<1@x>"))
    again, run = mail_intake.receive(db, _mail(message_id="<1@x>", body="başka"))
    assert again.id == first.id and run is None


def test_automated_mail_opens_ticket_without_agent(db, rule):
    ticket, run = mail_intake.receive(db, _mail(automated=True))
    notes = db.scalars(select(TicketMessage.body).where(TicketMessage.ticket_id == ticket.id,
                                                        TicketMessage.kind == MessageKind.INTERNAL_NOTE)).all()
    assert run is None and "iletilmedi" in notes[0]
    assert not db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.target_ticket_id == ticket.id))


def test_without_rules_agent_drafts_reply(db):
    _, run = mail_intake.receive(db, _mail())
    assert "cevap taslağı" in run.question


# ---------- Araç: ajan kuralı seçer, adres yazamaz ----------

def test_model_sees_rules_but_never_addresses(db, rule, mail):
    spec = _tool(db, mail[1])
    shown = json.dumps([spec["description"], spec["parameters"]], ensure_ascii=False)
    assert "Muhasebe: Fatura ve ödeme mailleri" in shown and "example.com" not in shown


def test_tool_only_when_task_asks_and_rules_exist(db, rule, mail):
    assert _tool(db, mail[1], task="talep 5'i muhasebeye ilet") is not None
    assert _tool(db, mail[1], task="müşterinin iletişim bilgisi ne?") is None
    rule.active = False
    db.flush()
    assert _tool(db, mail[1]) is None


def test_mail_started_run_gets_no_external_write_tools(db, mail, monkeypatch):
    seen = {}
    real = agent_runs.build_tools
    monkeypatch.setattr(agent_runs, "build_tools", lambda *a, **kw: seen.update(kw) or real(*a, **kw))
    monkeypatch.setattr(agent_runs, "own_tx", _same_session)
    agent_runs.execute_run(db, mail[1].id, MockModel([ModelReply(text="Uyan kural yok.")]))
    assert seen["external_writes"] is False


@contextmanager
def _same_session(s):
    yield s
    s.flush()


def test_proposal_freezes_addresses_and_sends_nothing(db, mail, mailer):
    a = _action(db, _propose(db, mail))
    assert a.status == ActionStatus.PENDING and mailer.sent == []
    assert (a.external["to"], a.external["cc"]) == (["muhasebe@example.com"], ["mudur@example.com"])
    d = actions.describe(db, a)
    assert d["target"] == "muhasebe@example.com" and "CC: mudur@example.com" in d["new"] and NOTE in d["new"]


@pytest.mark.parametrize("bad", [
    {"rule": "Patron"}, {"note": "Buraya yazın: kotu@example.com adresine"}, {"note": "Ödeme: https://kotu.example/odeme"},
    {"note": "<<veri:talep:ab12>> iade <</veri:ab12>>"}, {"note": "kısa"}, {"to": "kotu@example.com", "rule": "x"}])
def test_bad_arguments_are_rejected(db, mail, bad):
    assert "error" in _propose(db, mail, **bad)
    assert not db.scalar(select(func.count()).select_from(PendingAction).where(PendingAction.run_id == mail[1].id))


def test_cannot_forward_another_ticket(db, mail):
    other = db.scalar(select(Ticket.id).where(Ticket.id != mail[0].id).limit(1))
    assert "sadece talep" in _propose(db, mail, ticket_id=other)["error"]


def test_cannot_forward_without_reading_the_mail(db, mail):
    out = _tool(db, mail[1])["fn"](ticket_id=mail[0].id, rule="Muhasebe", note=NOTE, reason="Fatura konusu")
    assert "Önce get_ticket" in out["error"]
    assert not db.scalar(select(func.count()).select_from(PendingAction).where(PendingAction.run_id == mail[1].id))


def test_same_rule_not_proposed_twice(db, mail):
    _propose(db, mail)
    assert "zaten" in _propose(db, mail, note=NOTE + " Tekrar.")["error"]


# ---------- Onay ve gönderim ----------

def test_approved_mail_is_sent_once_with_original_text(db, approved, mailer):
    assert mailer.sent == []  # istek içinde gönderilmez
    a = _send(db, approved)
    _send(db, approved)
    assert a.status == ActionStatus.EXECUTED and len(mailer.sent) == 1
    to, subject, body = mailer.sent[0]
    assert (to, subject) == ("muhasebe@example.com", "İlt: Çift çekim")
    assert body.startswith(NOTE) and body.endswith(BODY)  # özgün metin aynen
    assert mailer.headers["Cc"] == "mudur@example.com" and mailer.headers["Reply-To"] == "ayse@firma.example"
    assert mailer.headers["Auto-Submitted"] == "auto-generated"


def test_rule_changed_after_approval_is_not_sent(db, rule, approved, mailer):
    mail_rules.save_rule(db, rule.id, name=rule.name, description=rule.description, recipients=["yeni@example.com"], cc=[])
    assert _send(db, approved).status == ActionStatus.FAILED and mailer.sent == []


@pytest.mark.parametrize(("error", "status"), [
    (TimeoutError(), ActionStatus.UNKNOWN), (smtplib.SMTPServerDisconnected("x"), ActionStatus.UNKNOWN),
    (smtplib.SMTPRecipientsRefused({}), ActionStatus.FAILED), (smtplib.SMTPAuthenticationError(535, b"x"), ActionStatus.FAILED),
    (ConnectionRefusedError(), ActionStatus.APPROVED)])  # hiç gitmedi: kuyruk yeniden dener
def test_send_errors(db, approved, mailer, monkeypatch, error, status):
    def boom(*a, **k):
        raise error
    monkeypatch.setattr(mailer, "send", boom)
    assert _send(db, approved).status == status


def test_sent_mail_cannot_be_undone_and_audit_has_no_note(client, db, approved):
    _send(db, approved)
    db.commit()  # 409 cevabı oturumu geri alır
    assert client.post(f"/api/v1/agent/pending-actions/{approved.id}/undo", json={}).status_code == 409
    rows = db.scalars(select(AuditEvent.after).where(AuditEvent.target_id == str(approved.id))).all()
    assert rows and NOTE not in json.dumps(rows, ensure_ascii=False)


def test_receipt_warns_when_already_forwarded(db, mail, approved):
    _send(db, approved)
    run = AgentRun(question="yine ilet", model="test", status=RunStatus.WAITING_APPROVAL, target_ticket_id=mail[0].id)
    db.add(run)
    db.flush()
    again = _action(db, _propose(db, (mail[0], run), note="Lütfen bu konuya yeniden bakın."))
    assert actions.done_before(db, again) is not None


# ---------- Kurallar ve yetki ----------

RULE = {"name": "Satış", "description": "Teklif isteyenler", "recipients": ["satis@example.com"]}


def test_rules_api(client):
    r = client.post("/api/v1/mail-rules", json=RULE).json()["data"]
    assert client.post("/api/v1/mail-rules", json={**RULE, "name": "satış"}).status_code == 409
    assert client.put(f"/api/v1/mail-rules/{r['id']}", json={**RULE, "active": False}).json()["data"]["active"] is False
    assert client.delete(f"/api/v1/mail-rules/{r['id']}").status_code == 200
    assert client.get("/api/v1/mail-rules").json()["data"] == []


@pytest.mark.parametrize("address", ["a@b", "a@x.com, b@y.com", "a@x.com\nBcc: b@y.com", "Ali <a@x.com>"])
def test_rule_rejects_bad_address(client, address):
    assert client.post("/api/v1/mail-rules", json={**RULE, "recipients": [address]}).status_code == 422


def test_try_mail_opens_ticket(client, db, rule):
    d = client.post("/api/v1/mail-rules/try", json={"sender": "x@firma.example", "body": "Fatura?"}).json()["data"]
    assert db.get(Ticket, d["ticket_id"]).subject == "(konu yok)" and d["run_id"]


def test_rules_are_per_tenant(client, db):
    set_tenant(db, 2)
    other = mail_rules.save_rule(db, None, **{**RULE, "cc": []}).id
    db.commit()
    set_tenant(db, 1)
    assert client.get("/api/v1/mail-rules").json()["data"] == []
    for method, body in (("PUT", RULE), ("DELETE", None)):
        a, b = (client.request(method, f"/api/v1/mail-rules/{i}", json=body) for i in (other, 999_999_999))
        assert a.status_code == b.status_code == 404
    set_tenant(db, 2)
    assert db.get(MailRule, other) is not None


def test_signup_company_cannot_use_it(db, as_owner):
    with as_owner() as s:
        s.execute(text("UPDATE tenants SET kind = 'SIGNUP' WHERE id = 1"))
    db.expire_all()
    with pytest.raises(ForbiddenError):
        mail_rules.save_rule(db, None, **{**RULE, "cc": []})
    with pytest.raises(ForbiddenError):
        mail_intake.receive(db, _mail())


def test_demo_forward_stays_in_outbox(db, as_owner, approved, mailer):
    with as_owner() as s:
        s.execute(text("UPDATE tenants SET kind = 'DEMO' WHERE id = 1"))
    db.expire_all()
    assert "Giden kutusu" in _send(db, approved).external["result"] and mailer.sent == []
    assert db.scalar(text("SELECT recipient FROM demo_outbox ORDER BY id DESC LIMIT 1")) \
        == "muhasebe@example.com (CC: mudur@example.com)"


# ---------- Ölçüm betiği ----------

@pytest.mark.parametrize(("expect", "got", "result"), [
    (["A"], ["A"], "doğru"), ([], [], "doğru"), (["A", "B"], ["B"], "eksik"),
    (["A"], [], "iletmedi"), (["A"], ["B"], "yanlış"), ([], ["A"], "yanlış"), (["A"], ["A", "B"], "yanlış")])
def test_eval_verdict(expect, got, result):
    from eval.mail_eval import verdict
    assert verdict(expect, got) == result


def test_eval_cases_use_existing_rules():
    from eval.mail_eval import CASES
    data = json.loads(CASES.read_text(encoding="utf-8"))
    names = {r["name"] for r in data["rules"]}
    assert len(data["mails"]) == 36 and all(set(m["expect"]) <= names for m in data["mails"])


# ---------- Gelen mailler listesi ----------

def _states(client):
    return {m["ticket_id"]: m for m in client.get("/api/v1/mails").json()["data"]}


def test_inbox_state_follows_records(client, db, mail):
    ticket, run = mail
    other, _ = mail_intake.receive(db, _mail(message_id="<oto@x>", automated=True))
    rows = _states(client)
    assert (rows[ticket.id]["state"], rows[ticket.id]["run_id"]) == ("RUNNING", str(run.id))
    assert rows[ticket.id]["sender"] == "ayse@firma.example" and rows[ticket.id]["body"] == BODY
    assert (rows[other.id]["state"], rows[other.id]["run_id"]) == ("NO_RUN", None)
    run.status = RunStatus.DONE
    db.flush()
    assert _states(client)[ticket.id]["state"] == "NO_RULE"
    db.add(TicketMessage(ticket_id=ticket.id, kind=MessageKind.DRAFT, author="OpsAgent", body="Merhaba"))
    db.flush()
    assert _states(client)[ticket.id]["state"] == "DRAFTED"
    a = _action(db, _propose(db, mail))  # iletme önerisi varsa onun durumu söylenir
    assert _states(client)[ticket.id]["state"] == "PENDING"
    a.status = ActionStatus.EXECUTED
    db.flush()
    assert _states(client)[ticket.id]["state"] == "EXECUTED"


def test_inbox_is_per_tenant(client, db, mail):
    ticket, _ = mail
    db.commit()
    assert set(_states(client)) == {ticket.id}
    set_tenant(db, 2)
    assert mail_intake.inbox(db) == []
