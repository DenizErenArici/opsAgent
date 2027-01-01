"""Mail iletme kuralları ve onaylanan iletme (DECISIONS #78).

Adresleri sadece insan (OWNER) yazar. Ajan kuralın adını ve açıklamasını görür, adresleri görmez; kuralı seçer,
kısa not yazar, insan onaylar, worker gönderir (external_actions.execute: en çok bir kez). Özgün maili nota
kod ekler: model müşterinin yazdığını değiştiremez. Yeni talep açan taraf: app/services/mail_intake.py.
"""
import re
import smtplib
import socket
import ssl
import uuid
from collections.abc import Callable
from urllib.parse import urlsplit

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core import config
from app.core.errors import ConflictError, ForbiddenError, InvalidInputError, NotFoundError
from app.core.tenancy import current_tenant
from app.models.enums import ActionStatus, TenantKind
from app.models.tables import MailRule, PendingAction, Tenant, Ticket
from app.services import audit, outbox
from app.services import tickets as tickets_service

TOOL = "forward_mail"
MAX_RULES = 20  # her kuralın açıklaması modelin girdisine eklenir
MAX_ADDRESSES = 5
# Virgül, boşluk ve <> yok: tek adres yerine gizlice birden çok alıcı yazılamaz.
ADDRESS = re.compile(r"[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")
UNRESOLVED = (ActionStatus.PENDING, ActionStatus.APPROVED, ActionStatus.UNKNOWN)


def check_allowed(s: Session) -> None:
    """Kendi kaydolan şirkette kapalı: alıcının onayı sorulmadan herkes bizim üzerimizden istediği adrese mail atardı.
    shortcut: alıcı adresi doğrulaması (bağlantıya tıklama) gelince kalkar."""
    if s.scalar(select(Tenant.kind).where(Tenant.id == current_tenant(s))) == TenantKind.SIGNUP:
        raise ForbiddenError("Mail yönlendirme bu şirkette henüz açık değil: önce alıcı adresi doğrulaması gerekiyor.")


def clean_address(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 200 or not ADDRESS.fullmatch(value):
        raise InvalidInputError(f"E-posta adresi geçersiz: {value[:60]}")
    return value


def list_rules(s: Session, active_only: bool = False) -> list[MailRule]:
    q = select(MailRule).order_by(MailRule.id)
    return list(s.scalars(q.where(MailRule.active.is_(True)) if active_only else q))


def _snapshot(r: MailRule) -> dict:
    return {"name": r.name, "description": r.description, "recipients": r.recipients, "cc": r.cc, "active": r.active}


def save_rule(s: Session, rule_id: int | None, *, name: str, description: str, recipients: list[str], cc: list[str],
              active: bool = True) -> MailRule:
    """rule_id None: yeni kural."""
    check_allowed(s)
    name, description = " ".join(name.split()), " ".join(description.split())
    if not name or not description:
        raise InvalidInputError("Kural adı ve açıklaması boş olamaz.")
    to = list(dict.fromkeys(clean_address(x) for x in recipients))
    copy = [x for x in dict.fromkeys(clean_address(x) for x in cc) if x not in to]
    if not to or len(to) > MAX_ADDRESSES or len(copy) > MAX_ADDRESSES:
        raise InvalidInputError(f"1-{MAX_ADDRESSES} alıcı ve en çok {MAX_ADDRESSES} CC yazın.")
    rule = MailRule() if rule_id is None else _get(s, rule_id)
    others = [r for r in list_rules(s) if r.id != rule_id]
    if rule_id is None and len(others) >= MAX_RULES:
        raise InvalidInputError(f"En fazla {MAX_RULES} kural olabilir.")
    if any(r.name.casefold() == name.casefold() for r in others):
        raise ConflictError("Bu adda bir kural var.")
    before = None if rule_id is None else _snapshot(rule)
    rule.name, rule.description, rule.recipients, rule.cc, rule.active = name, description, to, copy, active
    s.add(rule)
    s.flush()
    audit.record(s, audit.MAIL_RULE_CREATED if before is None else audit.MAIL_RULE_UPDATED, "mail_rule", rule.id,
                 before, _snapshot(rule))
    return rule


def _get(s: Session, rule_id: int) -> MailRule:
    rule = s.get(MailRule, rule_id)
    if rule is None:
        raise NotFoundError(f"Kural {rule_id} bulunamadı")
    return rule


def delete_rule(s: Session, rule_id: int) -> None:
    rule = _get(s, rule_id)
    audit.record(s, audit.MAIL_RULE_DELETED, "mail_rule", rule.id, _snapshot(rule))
    s.delete(rule)
    s.flush()


# ---------- Öneri, onay fişi, gönderim ----------

def target(s: Session, run_id: uuid.UUID, args: dict) -> dict:
    """Öneri anında: kuralın adresleri işleme kopyalanır. Onaylayanın gördüğü ile gönderilen aynı kalır."""
    t = tickets_service.get_ticket(s, args["ticket_id"])
    rules = {r.name: r for r in list_rules(s, active_only=True)}
    rule = rules.get(args["rule"])
    if rule is None:
        raise InvalidInputError(f"'{args['rule']}' adlı kural yok; geçerli adlar: {', '.join(rules)}")
    if s.scalar(select(PendingAction.id).where(
            PendingAction.tool_name == TOOL, PendingAction.args["ticket_id"].as_integer() == t.id,
            PendingAction.external["rule_id"].as_integer() == rule.id,
            or_(PendingAction.status.in_(UNRESOLVED),
                and_(PendingAction.run_id == run_id, PendingAction.status == ActionStatus.EXECUTED))).limit(1)):
        raise ConflictError("Bu talep bu kuralla zaten iletilmiş ya da onay bekliyor; yeniden önerme.")
    return {"kind": "mail", "server": "eposta", "rule_id": rule.id, "to": rule.recipients, "cc": rule.cc}


def forwarded_at(s: Session, a: PendingAction):
    """Aynı talep aynı kuralla daha önce iletildiyse onay zamanı (fişte uyarı)."""
    return s.scalar(select(func.max(PendingAction.decided_at)).where(
        PendingAction.tool_name == TOOL, PendingAction.status == ActionStatus.EXECUTED,
        PendingAction.args["ticket_id"].as_integer() == a.args["ticket_id"],
        PendingAction.external["rule_id"].as_integer() == a.external["rule_id"]))


def _subject(t: Ticket) -> str:
    return f"İlt: {' '.join(t.subject.split())}"[:200]


def describe(s: Session, a: PendingAction) -> dict:
    t = tickets_service.get_ticket(s, a.args["ticket_id"])
    cc = f"CC: {', '.join(a.external['cc'])}\n" if a.external["cc"] else ""
    return {"target": ", ".join(a.external["to"]), "field": "Mail iletme", "old": "",
            "new": f"Kural: {a.args['rule']}\n{cc}Konu: {_subject(t)}\n\n{a.args['note']}\n\n"
                   f"(Talep #{t.id} içindeki özgün mail notun altına eklenir.)"}


def _body(t: Ticket, note: str) -> str:
    c = t.customer
    return (f"{note}\n\n---------- İletilen mail ----------\n"
            f"Gönderen: {' '.join(c.contact_name.split())} <{c.email}>\nKonu: {' '.join(t.subject.split())}\n"
            f"Talep: {config.BASE_URL}/app/tickets/{t.id}\n\n{t.body}")


def sender(s: Session, a: PendingAction) -> Callable[[], tuple[str, str]] | None:
    """Gönderen fonksiyon; kural onaydan sonra değiştiyse None. Sonuç kodları mcp_client.send_write ile aynı."""
    ext, rule = a.external, s.get(MailRule, a.external["rule_id"])
    t = s.get(Ticket, a.args["ticket_id"])
    if rule is None or t is None or not rule.active or (rule.recipients, rule.cc) != (ext["to"], ext["cc"]):
        return None
    headers = {"Reply-To": t.customer.email, "Auto-Submitted": "auto-generated",  # otomatik yanıtlar cevap yazmasın
               # Her denemede aynı: elle yeniden gönderilirse alıcının sunucusu tekrarı tanıyabilir.
               "Message-ID": f"<{a.id}@{urlsplit(config.BASE_URL).hostname}>"}
    if ext["cc"]:
        headers["Cc"] = ", ".join(ext["cc"])
    subject, body = _subject(t), _body(t, a.args["note"])

    def send() -> tuple[str, str]:
        try:
            refused = outbox.send_mail(s, ", ".join(ext["to"]), subject, body, headers=headers)
        except (ConnectionRefusedError, socket.gaierror, smtplib.SMTPConnectError) as e:
            return "unreachable", type(e).__name__
        except (smtplib.SMTPResponseException, smtplib.SMTPRecipientsRefused, smtplib.SMTPNotSupportedError,
                ssl.SSLCertVerificationError, ValueError, RuntimeError) as e:
            return "refused", f"E-posta sunucusu kabul etmedi ({type(e).__name__})."
        except OSError as e:  # zaman aşımı, kopan bağlantı (SMTPException de OSError): gitmiş olabilir
            return "unknown", type(e).__name__
        if outbox.is_demo(s):
            return "done", "Demo: mail dışarı gönderilmedi, Giden kutusu'na yazıldı."
        if config.MAILER == "console":
            return "done", "Mail dışarı gönderilmedi, worker konsoluna yazıldı (MAILER=console)."
        return "done", "Gönderildi." + (f" Sunucunun kabul etmediği adresler: {', '.join(refused)}" if refused else "")
    return send
