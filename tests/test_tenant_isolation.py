"""Kiracı yalıtımı matrisi (Aşama 1a): kiracı 1 (Defterix) oturumu, kiracı 2'nin (Rezervix) kayıtlarına
hiçbir yoldan ulaşamaz. Her yol: API, ajan aracı, MCP aracı, panel sayfası.

Review Focus 5: başka kiracının kaydı için cevap, var olmayan bir kayıtla AYNI olmalı (id'yi
değiştirince birebir). "Yetkin yok" (403) demek kaydın var olduğunu sızdırırdı.
Her "sonuç yok" kontrolünün yanında kiracı 2'de aynı sorgunun sonuç verdiği de doğrulanır;
yoksa test boş veride geçerdi.
"""
import asyncio
import json
import re
import uuid

import pytest
from sqlalchemy import func, select

from app.agent.tools import TOOLS, build_tools
from app.core.tenancy import set_tenant
from app.models.enums import ActionStatus
from app.models.tables import AgentRun, Job, PendingAction, Ticket
from app.services import docs
from seed.rezervix import ID_OFFSET

REZ = ID_OFFSET + 1  # Rezervix'in ilk talebi, müşterisi ve makalesi
MISSING = 999_999_999  # hiçbir kiracıda yok


@pytest.fixture
def rez(db):
    """Kiracı 2'de bir run ve bekleyen öneri; oturum kiracı 1'e döner (testin kendisi Defterix)."""
    set_tenant(db, 2)
    run = AgentRun(question="rezervix sorusu", model="test")
    db.add(run)
    db.flush()
    action = PendingAction(run_id=run.id, tool_name="update_ticket_status",
                           args={"ticket_id": REZ, "status": "RESOLVED"}, reason="rezervix önerisi")
    db.add(action)
    db.commit()
    ids = {"run": run.id, "action": action.id}
    set_tenant(db, 1)
    return ids


def _same(rez_text: str, rez_id, missing_text: str, missing_id) -> bool:
    return rez_text.replace(str(rez_id), "<id>") == missing_text.replace(str(missing_id), "<id>")


def _pending_status(db, action_id):
    set_tenant(db, 2)
    try:
        db.expire_all()
        return db.get(PendingAction, action_id).status
    finally:
        set_tenant(db, 1)


# --- API -------------------------------------------------------------------------------------

API_BY_ID = [  # (yöntem, yol, gövde): Rezervix id'si ile var olmayan id aynı cevabı almalı
    ("GET", "/api/v1/tickets/{id}", None),
    ("PATCH", "/api/v1/tickets/{id}", {"priority": "LOW"}),
    ("POST", "/api/v1/tickets/{id}/messages", {"kind": "INTERNAL_NOTE", "author": "Elif", "body": "not"}),
    ("GET", "/api/v1/customers/{id}", None),
    ("GET", "/api/v1/articles/{id}", None),
    ("PUT", "/api/v1/articles/{id}", {"slug": "izolasyon", "title": "X", "body": "Y", "kind": "HELP",
                                      "status": "DRAFT"}),
]
API_BY_UUID = [
    ("GET", "/api/v1/agent/runs/{id}", None, "run"),
    ("POST", "/api/v1/agent/pending-actions/{id}/approve", {"decided_by": "Deniz"}, "action"),
    ("POST", "/api/v1/agent/pending-actions/{id}/reject", {"decided_by": "Deniz", "note": "gerek yok"}, "action"),
]
API_LISTS = {("GET", "/api/v1/tickets"), ("GET", "/api/v1/plans"), ("GET", "/api/v1/articles"),
             ("GET", "/api/v1/agent/pending-actions")}
API_CREATE = {("POST", "/api/v1/articles"), ("POST", "/api/v1/agent/runs")}


@pytest.mark.parametrize(("method", "path", "body"), API_BY_ID)
def test_api_by_id_hides_other_tenant(client, db, method, path, body):
    a = client.request(method, path.format(id=REZ), json=body)
    b = client.request(method, path.format(id=MISSING), json=body)
    assert a.status_code == 404 and _same(a.text, REZ, b.text, MISSING)


@pytest.mark.parametrize(("method", "path", "body", "key"), API_BY_UUID)
def test_api_by_uuid_hides_other_tenant(client, db, rez, method, path, body, key):
    missing = uuid.uuid4()
    a = client.request(method, path.format(id=rez[key]), json=body)
    b = client.request(method, path.format(id=missing), json=body)
    assert a.status_code == 404 and _same(a.text, rez[key], b.text, missing)
    assert _pending_status(db, rez["action"]) == ActionStatus.PENDING  # karar uygulanmadı


def test_api_lists_show_only_own_tenant(client, db, rez):
    tickets = client.get("/api/v1/tickets", params={"q": "randevu", "limit": 100}).json()["data"]
    assert all(t["id"] < ID_OFFSET for t in tickets)
    assert all(t["id"] < ID_OFFSET for t in client.get("/api/v1/tickets", params={"limit": 100}).json()["data"])
    assert {p["code"] for p in client.get("/api/v1/plans").json()["data"]} == {"STARTER", "PRO", "ENTERPRISE"}
    assert all(a["id"] < ID_OFFSET for a in client.get("/api/v1/articles").json()["data"])
    pending = client.get("/api/v1/agent/pending-actions").json()["data"]
    assert str(rez["action"]) not in {p["id"] for p in pending}
    # Kontrol: aynı aramalar kiracı 2'de sonuç verir (veri gerçekten orada).
    set_tenant(db, 2)
    assert db.scalar(select(func.count()).select_from(Ticket).where(Ticket.subject.ilike("%randevu%"))) > 0


def test_api_creates_rows_in_own_tenant(client, db):
    run_id = client.post("/api/v1/agent/runs", json={"question": "açık talepleri listele"}).json()["data"]["id"]
    article_id = client.post("/api/v1/articles", json={"slug": "yeni-izolasyon", "title": "Yeni",
                                                       "body": "Metin", "kind": "HELP", "status": "DRAFT"}
                             ).json()["data"]["id"]
    tenants = db.execute(select(AgentRun.tenant_id).where(AgentRun.id == uuid.UUID(run_id))).scalar()
    job_tenant = db.scalar(select(Job.tenant_id).where(Job.payload["run_id"].astext == run_id))
    from app.models.tables import Article
    assert (tenants, job_tenant, db.get(Article, article_id).tenant_id) == (1, 1, 1)


def test_matrix_covers_all_api_routes():
    # Yeni bir API yolu eklenip bu matrise girmezse kırmızı: yalıtım testi olmayan yol kalmasın.
    from app.main import app

    routes = {(m.upper(), re.sub(r"\{[^}]+\}", "{id}", p)) for p, ops in app.openapi()["paths"].items() for m in ops}
    covered = ({(m, p) for m, p, _ in API_BY_ID} | {(m, p) for m, p, _, _ in API_BY_UUID}
               | API_LISTS | API_CREATE)
    assert routes - covered == set()


# --- Ajan araçları -----------------------------------------------------------------------------

TOOL_BY_ID = [  # (araç, argümanlar): {id} Rezervix ya da var olmayan id ile doldurulur
    ("get_ticket", {"ticket_id": "{id}"}),
    ("get_customer_plan", {"customer_id": "{id}"}),
    ("draft_reply", {"ticket_id": "{id}", "body": "Merhaba, talebinizi inceledik."}),
    ("update_ticket_status", {"ticket_id": "{id}", "status": "RESOLVED"}),
    ("change_customer_plan", {"customer_id": "{id}", "plan_code": "PRO"}),
]
TOOL_LISTS = {"search_tickets", "list_plans", "search_docs"}


def _fill(args: dict, value) -> dict:
    return {k: (value if v == "{id}" else v) for k, v in args.items()}


@pytest.mark.parametrize(("name", "args"), TOOL_BY_ID)
def test_tool_by_id_hides_other_tenant(db, name, args):
    run = AgentRun(question="izolasyon", model="test")
    db.add(run)
    db.flush()
    tools = build_tools(db, run.id)
    before = db.scalar(select(func.count()).select_from(PendingAction))
    a = tools[name]["fn"](**_fill(args, REZ))
    b = tools[name]["fn"](**_fill(args, MISSING))
    assert "error" in a and _same(json.dumps(a, ensure_ascii=False), REZ, json.dumps(b, ensure_ascii=False), MISSING)
    assert db.scalar(select(func.count()).select_from(PendingAction)) == before  # öneri açılmadı


def test_tool_lists_show_only_own_tenant(db):
    set_tenant(db, 2)
    docs.reindex_all(db)  # fixture parça yüklemiyor; iki kiracı da sahte embedder'la indekslenir
    rez_hits = docs.search(db, "randevu iptal")
    rez_tickets = build_tools(db)["search_tickets"]["fn"](q="randevu")
    set_tenant(db, 1)
    docs.reindex_all(db)
    assert rez_hits and rez_tickets["tickets"]  # kontrol: kiracı 2'de sonuç var

    tools = build_tools(db)
    assert all(t["id"] < ID_OFFSET for t in tools["search_tickets"]["fn"](q="randevu")["tickets"])
    assert {p["code"] for p in tools["list_plans"]["fn"]()["plans"]} == {"STARTER", "PRO", "ENTERPRISE"}
    rez_refs = {r["ref"] for r in rez_hits}
    assert not rez_refs & {r["ref"] for r in tools["search_docs"]["fn"](query="randevu iptal")["results"]}


def test_matrix_covers_all_tools():
    assert set(TOOLS) - ({n for n, _ in TOOL_BY_ID} | TOOL_LISTS) == set()


# --- MCP ---------------------------------------------------------------------------------------

@pytest.mark.parametrize(("name", "args"), [(n, a) for n, a in TOOL_BY_ID if n in ("get_ticket", "get_customer_plan")])
def test_mcp_hides_other_tenant(db, monkeypatch, name, args):
    from mcp import Client

    from app import mcp_server
    from app.agent.masking import Masker

    monkeypatch.setattr(mcp_server, "open_session", lambda tenant_id: db)
    monkeypatch.setattr(mcp_server, "close_session", lambda s: None)
    server = mcp_server.build_server(Masker(), 1)

    async def call(value):
        async with Client(server) as c:
            return (await c.call_tool(name, _fill(args, value))).content[0].text

    a, b = asyncio.run(call(REZ)), asyncio.run(call(MISSING))
    assert '"error"' in a and _same(a, REZ, b, MISSING)


# --- Panel -------------------------------------------------------------------------------------

PANEL = [  # (yöntem, yol, form)
    ("GET", "/tickets/{id}", None),
    ("POST", "/tickets/{id}/update", {"status": "RESOLVED", "priority": ""}),
    ("POST", "/tickets/{id}/notes", {"author": "Elif", "body": "not"}),
    ("GET", "/articles/{id}", None),
    ("GET", "/articles/{id}/edit", None),
    ("POST", "/articles/{id}/edit", {"title": "X", "slug": "x-izolasyon", "kind": "HELP", "status": "DRAFT",
                                     "body": "Y"}),
]


@pytest.mark.parametrize(("method", "path", "form"), PANEL)
def test_panel_hides_other_tenant(client, method, path, form):
    a = client.request(method, path.format(id=REZ), data=form)
    b = client.request(method, path.format(id=MISSING), data=form)
    assert a.status_code == 404 and _same(a.text, REZ, b.text, MISSING)


@pytest.mark.parametrize(("method", "path", "form"), [
    ("GET", "/agent/runs/{id}", None),
    ("POST", "/agent/actions/{id}/approve", {"decided_by": "Deniz"}),
])
def test_panel_agent_hides_other_tenant(client, db, rez, method, path, form):
    key = "run" if "runs" in path else "action"
    missing = uuid.uuid4()
    a = client.request(method, path.format(id=rez[key]), data=form)
    b = client.request(method, path.format(id=missing), data=form)
    assert a.status_code == 404 and _same(a.text, rez[key], b.text, missing)
    assert _pending_status(db, rez["action"]) == ActionStatus.PENDING
