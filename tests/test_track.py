"""Aşama 5b Task 5 + 8: e-posta doğrulaması, müşterinin takip sayfası, takip sayfasından yanıt."""
import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core.tenancy import set_tenant
from app.models.enums import MessageKind, SubmissionStatus, TicketChannel
from app.models.tables import AgentRun, Customer, Ticket, TicketMessage, WidgetSubmission
from app.services import intake

NOW = datetime.now(timezone.utc)


def _submit(db, email, **kw):
    data = dict(email=email, contact_name="Ayşe", company_name="Yeni Ltd", subject="Fatura sorunu",
                body="Faturam iki kez kesildi.", category="BILLING", stamp=intake.form_stamp(NOW - timedelta(seconds=10)))
    intake.submit(db, intake.SubmissionIn(**{**data, **kw}), ip="1.2.3.4", tenant_slug="defterix", now=NOW)
    db.commit()


def _link(mailer, kind: str) -> str:
    body = mailer.sent[-1][2]
    return re.search(rf"https?://[^/\s]+(/{kind}/\S+)", body).group(1)


def _known(db) -> Customer:
    return db.scalars(select(Customer).order_by(Customer.id)).first()


def _track(db, mailer, **kw) -> tuple[str, Ticket]:
    _submit(db, _known(db).email, **kw)
    path = _link(mailer, "t")
    return path, db.scalars(select(Ticket).where(Ticket.channel == TicketChannel.WIDGET)).one()


def test_verify_accepts_and_redirects(anon_client, db, mailer):
    _submit(db, "yeni@example.com")
    r = anon_client.get(_link(mailer, "w"), follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/t/defterix/")
    c = db.scalars(select(Customer).where(Customer.email == "yeni@example.com")).one()
    t = db.scalars(select(Ticket).where(Ticket.customer_id == c.id)).one()
    assert t.channel == TicketChannel.WIDGET
    assert db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.started_by == "widget")) == 1
    assert len(mailer.sent) == 2 and "/t/defterix/" in mailer.sent[1][2]
    assert anon_client.get(r.headers["location"]).status_code == 200


def test_verify_single_use(anon_client, db, mailer):
    _submit(db, "yeni@example.com")
    link = _link(mailer, "w")
    assert anon_client.get(link, follow_redirects=False).status_code == 303
    assert anon_client.get(link, follow_redirects=False).status_code == 404


def test_verify_expired(anon_client, db, mailer):
    _submit(db, "yeni@example.com")
    sub = db.scalars(select(WidgetSubmission)).one()
    sub.created_at = NOW - timedelta(hours=25)
    db.commit()
    r = anon_client.get(_link(mailer, "w"), follow_redirects=False)
    assert r.status_code == 404 and "süresi" in r.text
    db.refresh(sub)
    assert sub.status == SubmissionStatus.EXPIRED and sub.ticket_id is None


def test_verify_twice_same_new_email_one_customer(anon_client, db, mailer):
    _submit(db, "yeni@example.com")
    first = _link(mailer, "w")
    _submit(db, "yeni@example.com", subject="Başka konu", body="Entegrasyon çalışmıyor.")
    second = _link(mailer, "w")
    assert anon_client.get(first, follow_redirects=False).status_code == 303
    assert anon_client.get(second, follow_redirects=False).status_code == 303
    assert db.scalar(select(func.count()).select_from(Customer).where(Customer.email == "yeni@example.com")) == 1


def test_track_shows_only_customer_and_reply(anon_client, db, mailer):
    path, t = _track(db, mailer)
    for kind, body in [(MessageKind.DRAFT, "GIZLI TASLAK"), (MessageKind.INTERNAL_NOTE, "GIZLI NOT"),
                       (MessageKind.REPLY, "Onaylı cevap metni"), (MessageKind.CUSTOMER, "Müşteri ek mesajı")]:
        db.add(TicketMessage(ticket_id=t.id, kind=kind, author="x", body=body))
    db.commit()
    r = anon_client.get(path)
    assert r.status_code == 200
    assert "Faturam iki kez kesildi." in r.text and "Onaylı cevap metni" in r.text and "Müşteri ek mesajı" in r.text
    assert "GIZLI" not in r.text


def test_track_progress_line(anon_client, db, mailer):
    path, t = _track(db, mailer)

    def now() -> str | None:
        m = re.search(r'aria-current="step">([^<]+)<', anon_client.get(path).text)
        return m and m.group(1)

    def say(kind, minutes):
        db.add(TicketMessage(ticket_id=t.id, kind=kind, author="x", body="metin",
                             created_at=datetime.now(timezone.utc) + timedelta(minutes=minutes)))
        db.commit()

    assert now() == "Alındı"
    say(MessageKind.DRAFT, 1)  # onaysız taslak ilerleme sayılmaz
    assert now() == "Alındı"
    say(MessageKind.REPLY, 2)
    assert now() == "Cevaplandı"
    say(MessageKind.CUSTOMER, 3)  # müşteri yeniden yazdı
    assert now() == "İnceleniyor"
    t.status = TicketStatus.WITHDRAWN
    db.commit()
    assert now() is None


def test_track_headers(anon_client, db, mailer):
    path, _ = _track(db, mailer)
    r = anon_client.get(path)
    assert r.headers["referrer-policy"] == "same-origin"  # no-referrer form POST'unda Origin: null yapar
    assert r.headers["x-robots-tag"] == "noindex"
    assert r.headers["cache-control"] == "no-store"


def test_track_wrong_tenant_404(tenant2, anon_client, db, mailer):
    path, _ = _track(db, mailer)
    assert anon_client.get(path.replace("/t/defterix/", "/t/rezervix/")).status_code == 404
    assert anon_client.get("/t/defterix/yanlis-anahtar").status_code == 404
    assert anon_client.get("/t/yok/" + path.rsplit("/", 1)[1]).status_code == 404


def test_track_escapes_html(anon_client, db, mailer):
    path, _ = _track(db, mailer, subject="<script>x</script>")
    r = anon_client.get(path)
    assert "<script>x</script>" not in r.text and "&lt;script&gt;" in r.text


# ---------- Task 8: takip sayfasından yanıt ----------

from app.core import config  # noqa: E402
from app.models.enums import TicketStatus  # noqa: E402


def _reply(client, path, body, origin=None):
    return client.post(f"{path}/reply", data={"body": body}, headers={"Origin": origin or config.BASE_URL},
                       follow_redirects=False)


def test_reply_adds_message_and_run(anon_client, db, mailer):
    path, t = _track(db, mailer)
    runs = db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.started_by == "widget"))
    r = _reply(anon_client, path, "Dekontu ekte gönderdim.")
    assert r.status_code == 303 and r.headers["location"] == path
    msgs = db.scalars(select(TicketMessage).where(TicketMessage.ticket_id == t.id,
                                                  TicketMessage.kind == MessageKind.CUSTOMER)).all()
    assert [m.body for m in msgs] == [t.body, "Dekontu ekte gönderdim."]  # ilk metin + yanıt
    assert db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.started_by == "widget")) == runs + 1
    assert "Dekontu ekte gönderdim." in anon_client.get(path).text


def test_reply_resolved_rejected(anon_client, db, mailer):
    path, t = _track(db, mailer)
    t.status = TicketStatus.RESOLVED
    db.commit()
    r = _reply(anon_client, path, "Bir şey daha")
    assert r.status_code == 409 and "kapandı" in r.text


def test_reply_wrong_origin_403(anon_client, db, mailer):
    path, _ = _track(db, mailer)
    assert _reply(anon_client, path, "x", origin="https://kotu.example").status_code == 403


@pytest.mark.parametrize("body", ["", "   ", "x" * 5001])
def test_reply_length_limit(anon_client, db, mailer, body):
    path, _ = _track(db, mailer)
    assert _reply(anon_client, path, body).status_code == 422


def test_reply_bad_token_404(anon_client, db, mailer):
    assert _reply(anon_client, "/t/defterix/yanlis", "merhaba").status_code == 404


def test_reply_kept_when_agent_quota_full(anon_client, db, mailer, monkeypatch):
    """Kod incelemesi (28 Aralık): günlük ajan hakkı dolunca müşterinin yanıtı kaybolmasın; talep ajansız kalır."""
    from app.core.errors import TooManyRequestsError
    from app.services import agent_runs
    path, t = _track(db, mailer)

    def full(*a, **kw):
        raise TooManyRequestsError("Bugünkü görev hakkı doldu.")
    monkeypatch.setattr(agent_runs, "create_run", full)
    assert _reply(anon_client, path, "Dekontu gönderdim.").status_code == 303
    bodies = db.scalars(select(TicketMessage.body).where(TicketMessage.ticket_id == t.id)).all()
    assert "Dekontu gönderdim." in bodies


def test_status_after_customer_reply_does_not_ask_for_a_reply(anon_client, db, mailer):
    path, ticket = _track(db, mailer)
    ticket.status = "WAITING"
    start = ticket.created_at  # veritabanı saati: NOW dosya yüklenirken alınır, yavaş koşuda (CI) geride kalır
    db.add(TicketMessage(ticket_id=ticket.id, kind=MessageKind.REPLY, author="onay@example.com", body="Dekont?",
                         created_at=start + timedelta(minutes=1)))
    db.commit()
    assert "Sizden yanıt bekleniyor" in anon_client.get(path).text
    db.add(TicketMessage(ticket_id=ticket.id, kind=MessageKind.CUSTOMER, author="Ayşe", body="Ekte",
                         created_at=start + timedelta(minutes=2)))
    db.commit()
    page = anon_client.get(path).text
    assert "Yanıtınız alındı" in page and "Sizden yanıt bekleniyor" not in page
