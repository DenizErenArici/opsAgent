"""E-posta gönderici: tek arayüz, üç uygulama (spec §6.5).

- console: geliştirme. Metni sadece süreç çıktısına (stdout) yazar; log sistemine değil, böylece giriş
  kodu log dosyasına ya da uzak log toplayıcıya hiç düşmez (spec §6.3 "kod asla ağdan okunamaz").
- fake: testler. Gönderilenleri listede tutar.
- smtp: gerçek gönderim (STARTTLS, sertifika + alan adı doğrulanır). Servis e-posta aşamasında seçilir; ayarları kullanıcı .env'e ekler.

Hepsi önce başlık enjeksiyonunu reddeder: alıcı ya da konuda CR/LF varsa saldırgan "Bcc:" gibi
yeni bir başlık ekleyebilirdi (spec §6.4).
"""
import smtplib
import ssl
import sys
from email.message import EmailMessage
from typing import Protocol

from app.core import config


Headers = dict[str, str]  # ek başlıklar: Cc, Reply-To ...


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str, headers: Headers | None = None) -> list[str]:
        """Dönen: sunucunun kabul etmediği alıcılar (hepsi reddedilirse hata fırlatır)."""


def check_header(value: str) -> str:
    if "\r" in value or "\n" in value:
        raise ValueError("e-posta başlığında satır sonu olamaz")
    return value


class ConsoleMailer:
    def send(self, to: str, subject: str, body: str, headers: Headers | None = None) -> list[str]:
        extra = "".join(f"{k}: {check_header(v)}\n" for k, v in (headers or {}).items())
        check_header(to), check_header(subject)
        print(f"\n--- e-posta (konsol) ---\nKime: {to}\nKonu: {subject}\n{extra}\n{body}\n------------------------\n",
              file=sys.stdout, flush=True)
        return []


class FakeMailer:
    def __init__(self):
        self.sent: list[tuple[str, str, str]] = []
        self.headers: Headers = {}  # son mailin ek başlıkları

    def send(self, to: str, subject: str, body: str, headers: Headers | None = None) -> list[str]:
        for value in (to, subject, *(headers or {}).values()):
            check_header(value)
        self.sent.append((to, subject, body))
        self.headers = headers or {}
        return []


class SmtpMailer:
    def __init__(self, host: str, port: int, user: str, password: str, sender: str):
        self.host, self.port, self.user, self.password, self.sender = host, port, user, password, sender

    def send(self, to: str, subject: str, body: str, headers: Headers | None = None) -> list[str]:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.sender, check_header(to), check_header(subject)
        for name, value in (headers or {}).items():
            msg[name] = check_header(value)
        msg.set_content(body)
        with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
            # Bağlamsız starttls() sertifikayı doğrulamaz: araya giren sahte sunucu kodu okuyabilirdi.
            smtp.starttls(context=ssl.create_default_context())
            if self.user:
                smtp.login(self.user, self.password)
            return sorted(smtp.send_message(msg) or {})  # alıcılar To + Cc başlıklarından


_fake = FakeMailer()  # testler gönderilen kodu buradan okur


def get_mailer() -> Mailer:
    kind = config.MAILER
    if kind == "fake":
        return _fake
    if kind == "console":
        return ConsoleMailer()
    if kind == "smtp":
        if not (config.SMTP_HOST and config.MAIL_FROM):
            raise RuntimeError("MAILER=smtp ama SMTP_HOST ya da MAIL_FROM boş: .env'e ekle.")
        return SmtpMailer(config.SMTP_HOST, config.SMTP_PORT, config.SMTP_USER, config.SMTP_PASSWORD,
                          config.MAIL_FROM)
    raise RuntimeError(f"bilinmeyen MAILER: {kind!r} (console | fake | smtp)")
