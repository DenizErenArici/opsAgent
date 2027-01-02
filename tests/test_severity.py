"""Talebin önemi: sınıflandırıcı kararı, worker işi, insan kararına dokunmama, sebebin panele dönmesi."""
import math

import httpx
import pytest
from sqlalchemy import func, select

from app.agent import severity as clf_mod
from app.agent.severity import Severity, SeverityClassifier
from app.models.enums import Priority, TicketChannel
from app.models.tables import Job, Ticket
from app.services import audit, mail_intake, severity, tickets


def _ollama(first: dict, confirm: str = "yes"):
    """İlk soruya harf olasılıkları, doğrulama sorusuna yes/no döner."""
    import json

    def answer(request):
        asks_yes = '"yes" or "no"' in json.loads(request.content)["messages"][0]["content"]
        top = {confirm: 1.0} if asks_yes else first
        return httpx.Response(200, json={"logprobs": [{"top_logprobs": [
            {"token": k, "logprob": math.log(v)} for k, v in top.items()]}]})
    return SeverityClassifier("m", "http://o", httpx.Client(transport=httpx.MockTransport(answer)))


@pytest.mark.parametrize("first, confirm, priority, reason", [
    ({"A": 0.9, "D": 0.1}, "yes", "HIGH", "WORK_STOPPED"),
    ({"A": 0.3, "B": 0.4, "D": 0.3}, "yes", "HIGH", "SECURITY"),  # ciddi seçeneklerin toplamı sayılır
    ({"A": 0.9, "D": 0.1}, "no", "MEDIUM", "DEGRADED"),  # ikinci soru doğrulamadı
    ({"E": 1.0}, "yes", "LOW", "QUESTION"),
])
def test_rate(first, confirm, priority, reason):
    r = _ollama(first, confirm).rate("Konu", "Metin")
    assert (r.priority, r.reason) == (priority, reason)


def test_no_answer_is_none():
    assert _ollama({"Merhaba": 1.0}).rate("Konu", "Metin") is None


class Fixed:
    def __init__(self, priority=Priority.HIGH, reason="WORK_STOPPED", during=None):
        self.out, self.during = Severity(priority, reason, 1.0), during

    def rate(self, subject, body):
        if self.during:
            self.during()
        return self.out


def _mail(db, **kw) -> Ticket:
    return mail_intake.receive(db, mail_intake.MailIn("biri@example.com", "Biri", "Fatura", "Kesemiyoruz", **kw))[0]


def test_new_mail_ticket_is_rated_by_worker(db, monkeypatch, as_role):
    monkeypatch.setattr(severity, "get_severity", lambda: Fixed())
    t = _mail(db)
    assert t.priority == Priority.MEDIUM and t.channel == TicketChannel.MAIL
    assert db.scalar(select(func.count()).select_from(Job).where(
        Job.kind == "severity", Job.payload["ticket_id"].as_integer() == t.id)) == 1
    severity.rate_ticket(db, {"ticket_id": t.id})
    assert t.priority == Priority.HIGH
    assert audit.history(db, "ticket", t.id)[-1].after == {"priority": "HIGH", "reason": "WORK_STOPPED"}
    c = as_role("AGENT")
    assert c.get(f"/api/v1/tickets/{t.id}").json()["data"]["priority_reason"] == "WORK_STOPPED"
    c.patch(f"/api/v1/tickets/{t.id}", json={"priority": "LOW"})
    assert c.get(f"/api/v1/tickets/{t.id}").json()["data"]["priority_reason"] is None  # artık insanın kararı


def test_human_decision_wins_even_during_the_model_call(db, monkeypatch):
    t = _mail(db)
    monkeypatch.setattr(severity, "get_severity", lambda: Fixed(
        during=lambda: tickets.update_ticket(db, t.id, priority=Priority.LOW)))
    severity.rate_ticket(db, {"ticket_id": t.id})
    assert t.priority == Priority.LOW


def test_automated_mail_and_disabled_model(db, monkeypatch):
    before = select(func.count()).select_from(Job).where(Job.kind == "severity")
    n = db.scalar(before)
    t = _mail(db, automated=True)
    assert db.scalar(before) == n
    clf_mod.get_severity.cache_clear()
    severity.rate_ticket(db, {"ticket_id": t.id})  # SEVERITY_MODEL boş (conftest): dokunmaz
    assert t.priority == Priority.MEDIUM
