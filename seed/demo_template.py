"""Demo şablonu (Aşama 6a): 'Demoyu dene' her tıklamada bu kiracının kopyasını açar (clone_demo_tenant).

Küçük profil verisi + indeks + 2 vitrin run'ı (mock model: dış servis ve kota yok). Defterix/Rezervix'e
dokunmaz: kendi kiracısını siler (CASCADE) ve yeniden yazar. id'ler elle verilmez (sayaç ortak), yabancı
anahtarlar yeni id'lere çevrilir. Komut: python -m seed --profile demo-template
"""
import logging
import os
from collections.abc import Callable

from sqlalchemy import insert, select, text
from sqlalchemy.orm import Session

from app.agent.adapters.scenario import ScenarioModel
from app.agent.mcp_client import Endpoint, McpUnavailable
from app.core import config
from app.core.tenancy import set_tenant
from app.models.enums import McpAuth, TicketStatus
from app.models.tables import Article, Customer, McpServer, Plan, Subscription, Ticket, TicketMessage
from app.services import agent_runs, docs, mail_rules

from .facts import DEFTERIX_TENANT, PROFILES, SEED
from .generate import generate

SLUG = "demo-sablon"
log = logging.getLogger(__name__)
# Demoda mail dışarı gitmez (outbox.send_mail); example.com zaten kimseye ait değil.
MAIL_RULES = [
    ("Muhasebe", "Fatura, ödeme, dekont, iade ve tahsilat konulu mailler", "muhasebe@example.com", []),
    ("Satış", "Yeni müşteri, fiyat teklifi, toplantı ya da plan yükseltme isteyen mailler", "satis@example.com", []),
    ("Hukuk ve KVKK", "Kişisel verinin silinmesi, KVKK başvurusu, sözleşme ya da resmi yazı içeren mailler",
     "hukuk@example.com", ["yonetim@example.com"]),
]


def _insert(s: Session, model, rows: list[dict], tid: int, fks: dict[str, dict[int, int]]) -> dict[int, int]:
    """Satırları id'siz yazar; eski id -> yeni id. fks: sütun -> eşleme (ör. customer_id)."""
    if not rows:
        return {}
    out = [{**{k: v for k, v in r.items() if k != "id"}, "tenant_id": tid,
            **{col: m[r[col]] for col, m in fks.items()}} for r in rows]
    new = s.scalars(insert(model).returning(model.id, sort_by_parameter_order=True), out).all()
    return {r["id"]: n for r, n in zip(rows, new, strict=True)}


def build(s: Session, seed: int = SEED, *, fetch: Callable[[Endpoint], list[dict]] | None = None) -> int:
    """Şablonu sıfırdan kurar, kiracı id'sini döndürür. Sahip rolüyle; commit çağıranın.
    fetch (seed komutunda mcp_client.list_tools): örnek ödeme sunucusunun araç listesi; verilmezse ya da
    sunucu kapalıysa şablon MCP'siz kurulur (testler ağa çıkmaz)."""
    # Sadece TEMPLATE: slug'a göre silmek o adı almış bir müşteri şirketini silebilirdi (create_tenant artık
    # 'demo-*' slug'ını kayda vermez; eski bir çakışmada INSERT hata verir, veri silinmez).
    s.execute(text("DELETE FROM tenants WHERE kind = 'TEMPLATE'"))
    tid = s.scalar(text("INSERT INTO tenants (slug, name, description, kind) VALUES (:s, :n, :d, 'TEMPLATE') "
                        "RETURNING id"),
                   {"s": SLUG, "n": DEFTERIX_TENANT["name"], "d": DEFTERIX_TENANT["description"]})
    data = generate(seed, PROFILES["small"])
    plans = _insert(s, Plan, data.plans, tid, {})
    customers = _insert(s, Customer, data.customers, tid, {})
    _insert(s, Subscription, data.subscriptions, tid, {"customer_id": customers, "plan_id": plans})
    tickets = _insert(s, Ticket, data.tickets, tid, {"customer_id": customers})
    _insert(s, TicketMessage, data.messages, tid, {"ticket_id": tickets})
    _insert(s, Article, data.articles, tid, {})

    set_tenant(s, tid)  # ORM filtresi ve yeni satırların tenant_id'si bu kiracı
    docs.reindex_all(s)
    open_ticket = s.scalar(select(Ticket.id).where(Ticket.status == TicketStatus.OPEN).order_by(Ticket.id))
    # Vitrin run'ları mock modelle; denetleyici de mock (.env'deki gerçek model çağrılmasın).
    previous = os.environ.get("SUPERVISOR_MODEL")
    os.environ["SUPERVISOR_MODEL"] = "mock"
    try:
        for question in ("açık talepleri listele", f"talep {open_ticket} durumunu çözüldü yap"):
            agent_runs.start_run(s, question, ScenarioModel())
    finally:
        if previous is None:
            os.environ.pop("SUPERVISOR_MODEL", None)
        else:
            os.environ["SUPERVISOR_MODEL"] = previous
    for name, description, to, cc in MAIL_RULES:
        mail_rules.save_rule(s, None, name=name, description=description, recipients=[to], cc=cc)
    if fetch is not None:
        _connect_billing(s, fetch)
    return tid


def _connect_billing(s: Session, fetch: Callable[[Endpoint], list[dict]]) -> None:
    """Örnek ödeme sunucusu anahtarsız (her demo klonunda token farklı olurdu); sadece salt okunur araçlar açık."""
    url = config.DEMO_EGRESS_ALLOW[0]
    try:
        tools = fetch(Endpoint(url, None))
    except McpUnavailable as e:
        log.warning("Demo şablonu MCP'siz kuruldu: %s (python -m examples.billing_mcp --no-auth açık mı?)", e.message)
        return
    s.add(McpServer(name="odeme", label="Ödeme sistemi", url=url, auth=McpAuth.NONE, token_version=1, tools=tools,
                    enabled_tools=[t["name"] for t in tools if t.get("read_only") is True], active=True))
    s.flush()
