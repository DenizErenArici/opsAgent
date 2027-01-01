"""E-posta gönderici arayüzü (Aşama 1b): konsol, sahte, SMTP; başlık enjeksiyonu reddi."""
import pytest

from app.core import mailer as mailer_mod
from app.core.mailer import ConsoleMailer, FakeMailer, SmtpMailer


@pytest.mark.parametrize(("to", "subject"), [
    ("a@example.com\r\nBcc: x@evil.example", "Kod"),
    ("a@example.com", "Kod\nBcc: x@evil.example"),
    ("a@example.com\n", "Kod"),
])
def test_header_injection_rejected(to, subject):
    m = FakeMailer()
    with pytest.raises(ValueError):
        m.send(to, subject, "gövde")
    assert m.sent == []


def test_fake_mailer_records():
    m = FakeMailer()
    m.send("a@example.com", "Kod", "123456")
    assert m.sent == [("a@example.com", "Kod", "123456")]


def test_console_mailer_prints_not_logs(capsys, caplog):
    ConsoleMailer().send("a@example.com", "Kod", "gizli 123456")
    assert "123456" in capsys.readouterr().out
    assert "123456" not in caplog.text  # log sistemi (dosya/uzak toplayıcı) koda hiç dokunmaz


def test_smtp_mailer_uses_starttls(monkeypatch):
    calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            calls.append(("connect", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, context=None):
            calls.append(("starttls",))

        def login(self, user, password):
            calls.append(("login", user))

        def send_message(self, msg):
            calls.append(("send", msg["To"], msg["Subject"], msg["From"]))

    monkeypatch.setattr(mailer_mod.smtplib, "SMTP", FakeSMTP)
    SmtpMailer("smtp.example.com", 587, "kullanici", "parola", "noreply@example.com").send(
        "a@example.com", "Kod", "123456")
    assert calls == [("connect", "smtp.example.com", 587), ("starttls",), ("login", "kullanici"),
                     ("send", "a@example.com", "Kod", "noreply@example.com")]



def test_smtp_starttls_verifies_certificate(monkeypatch):
    """Bağlamsız starttls() sunucu sertifikasını doğrulamaz: araya giren biri giriş kodunu okuyabilirdi."""
    import ssl
    seen = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, context=None): seen["context"] = context
        def login(self, user, password): pass
        def send_message(self, msg): pass

    monkeypatch.setattr(mailer_mod.smtplib, "SMTP", FakeSMTP)
    SmtpMailer("smtp.example.com", 587, "", "", "noreply@example.com").send("a@example.com", "Kod", "1")
    ctx = seen["context"]
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname



def test_smtp_sends_to_cc_and_reports_refused(monkeypatch):
    """Zarftaki alıcılar To + Cc; biri reddedilirse diğerleri gider ve hangisinin gitmediği döner."""
    sent = {}

    class FakeSMTP(mailer_mod.smtplib.SMTP):
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, context=None): pass
        def ehlo_or_helo_if_needed(self): pass
        def sendmail(self, from_addr, to_addrs, msg, *a, **k):
            sent["to"] = to_addrs
            return {"c@example.com": (550, b"yok")}

    monkeypatch.setattr(mailer_mod.smtplib, "SMTP", FakeSMTP)
    m = SmtpMailer("smtp.example.com", 587, "", "", "noreply@example.com")
    assert m.send("a@example.com, b@example.com", "K", "g", {"Cc": "c@example.com"}) == ["c@example.com"]
    assert sent["to"] == ["a@example.com", "b@example.com", "c@example.com"]
    with pytest.raises(ValueError):
        m.send("a@example.com", "K", "g", {"Reply-To": "x@example.com\nBcc: y@example.com"})


def test_get_mailer_fake_is_shared(monkeypatch):
    monkeypatch.setattr(mailer_mod.config, "MAILER", "fake")
    assert mailer_mod.get_mailer() is mailer_mod.get_mailer()


def test_get_mailer_smtp_requires_settings(monkeypatch):
    monkeypatch.setattr(mailer_mod.config, "MAILER", "smtp")
    monkeypatch.setattr(mailer_mod.config, "SMTP_HOST", "")
    with pytest.raises(RuntimeError, match="SMTP_HOST"):
        mailer_mod.get_mailer()
