"""Yol yol kimlik ve rol matrisi (Aşama 1b Task 6).

Her yol ya herkese açık (PUBLIC) ya da MIN_ROLE'de rolü yazılı. Yeni bir yol rolü belirlenmeden
eklenirse test_every_route_has_min_role kırmızı olur: "unutulmuş açık uç" kalmaz.
"""
import re
import uuid

import pytest
from fastapi.routing import APIRoute

from app.api.v1 import agent, articles, audit, crawl, customers, overview, plans, quality, tickets, webhooks, data_io, widget, evals, mail_rules, mcp_servers, team, outbox, notifications, work_queue
from app.main import app
from app.models.enums import ROLE_RANK, Role
from app.web.auth_routes import router as auth_router
from app.web.routes import router as web_router
from app.web.widget_routes import router as widget_router
from app.web.spa import router as spa_router

V, AG, AP = Role.VIEWER, Role.AGENT, Role.APPROVER


def _routes(router, prefix=""):
    return {(m, prefix + r.path) for r in router.routes if isinstance(r, APIRoute) for m in r.methods}


ROUTES = (set().union(*(_routes(m.router, "/api/v1") for m in (agent, articles, audit, crawl, customers, overview, plans, quality, tickets, webhooks, data_io, widget, evals, mail_rules, mcp_servers, team, outbox, notifications, work_queue)))
          | _routes(mail_rules.inbox_router, "/api/v1") | _routes(web_router) | _routes(auth_router) | _routes(spa_router) | _routes(widget_router))
# React kabuğu (/app) ve tanıtım sayfası (/) statik ve veri içermez (kod zaten açık repoda); veri /api arkasında, kimlik orada.
PUBLIC = {("GET", "/login"), ("POST", "/login"), ("POST", "/login/verify"),
          ("GET", "/signup"), ("POST", "/signup"), ("POST", "/signup/verify"),
          ("POST", "/demo"), ("GET", "/demo/site"), ("GET", "/invite/{token}"), ("POST", "/invite/{token}"), ("POST", "/invite/{token}/verify"), ("GET", "/app"), ("GET", "/app/{path:path}"), ("GET", "/")}
# Widget (Aşama 5b): müşteriye açık; kimlik yerine widget anahtarı / takip anahtarı + hız sınırı.
PUBLIC |= {("GET", "/w/{public_key}"), ("POST", "/w/{public_key}/submit"), ("GET", "/w/{slug}/verify/{token}"),
           ("GET", "/t/{slug}/{token}"), ("GET", "/w/{public_key}/suggest"), ("GET", "/w/{public_key}/a/{slug}"),
           ("POST", "/t/{slug}/{token}/reply"), ("POST", "/t/{slug}/{token}/withdraw")}
MIN_ROLE = {
    ("GET", "/api/v1/plans"): V, ("GET", "/api/v1/customers/{customer_id}"): V,
    ("GET", "/api/v1/mails"): V, ("GET", "/api/v1/tickets"): V, ("GET", "/api/v1/tickets/{ticket_id}"): V,
    ("PATCH", "/api/v1/tickets/{ticket_id}"): AG, ("POST", "/api/v1/tickets/{ticket_id}/messages"): AG,
    ("GET", "/api/v1/articles"): V, ("GET", "/api/v1/articles/{article_id}"): V,
    ("POST", "/api/v1/articles"): AG, ("PUT", "/api/v1/articles/{article_id}"): AG,
    ("DELETE", "/api/v1/articles/{article_id}"): AP,
    ("GET", "/api/v1/queue"): V, ("PUT", "/api/v1/queue/{kind}/{ref}/claim"): AG,
    ("DELETE", "/api/v1/queue/{kind}/{ref}/claim"): AG, ("POST", "/api/v1/queue/run/{ref}/close"): AG,
    ("GET", "/api/v1/notifications"): V, ("POST", "/api/v1/notifications/seen"): V,
    ("GET", "/api/v1/agent/suggestions"): AG,
    ("POST", "/api/v1/agent/runs"): AG, ("GET", "/api/v1/agent/runs/{run_id}"): V,
    ("GET", "/api/v1/agent/pending-actions"): V,
    ("POST", "/api/v1/agent/pending-actions/{action_id}/approve"): AP,
    ("POST", "/api/v1/agent/pending-actions/{action_id}/reject"): AP,
    ("POST", "/api/v1/agent/pending-actions/{action_id}/resolve"): AP,
    ("POST", "/api/v1/agent/pending-actions/{action_id}/undo"): AP,
    ("POST", "/api/v1/agent/runs/{run_id}/cancel"): AG,
    ("GET", "/api/v1/agent/runs"): V, ("GET", "/api/v1/me"): V, ("GET", "/api/v1/overview"): V, ("GET", "/api/v1/quality"): V,
    ("GET", "/api/v1/evals/{kind}"): V, ("GET", "/api/v1/evals/reports/{name}"): V,
    ("GET", "/api/v1/evals/reports/{name}/cases/{case_id}/{repeat}"): V, ("GET", "/api/v1/evals/compare"): V, ("GET", "/api/v1/audit"): Role.OWNER, ("GET", "/api/v1/outbox"): Role.OWNER,
    ("POST", "/api/v1/tickets/{ticket_id}/drafts/{message_id}/edit"): AG,
    ("POST", "/api/v1/tickets/{ticket_id}/drafts/{message_id}/approve"): AP,
    ("POST", "/api/v1/tickets/{ticket_id}/drafts/{message_id}/discard"): AG,
    ("GET", "/api/v1/tickets/{ticket_id}/drafts/{message_id}/versions"): V,
    **{(m, "/api/v1/webhooks" + p): Role.OWNER for m, p in [
        ("GET", ""), ("POST", ""), ("PATCH", "/{endpoint_id}"), ("DELETE", "/{endpoint_id}"),
        ("POST", "/{endpoint_id}/rotate"), ("POST", "/{endpoint_id}/test"), ("GET", "/{endpoint_id}/deliveries"),
        ("POST", "/deliveries/{delivery_id}/resend")]},
    **{(m, "/api/v1/mcp-servers" + p): Role.OWNER for m, p in [
        ("GET", ""), ("POST", ""), ("PATCH", "/{server_id}"), ("DELETE", "/{server_id}"),
        ("POST", "/{server_id}/rotate"), ("POST", "/{server_id}/refresh"), ("PUT", "/{server_id}/tools")]},
    **{(m, "/api/v1/mail-rules" + p): Role.OWNER for m, p in [
        ("GET", ""), ("POST", ""), ("POST", "/try"), ("PUT", "/{rule_id}"), ("DELETE", "/{rule_id}")]},
    **{(m, "/api/v1/team" + p): Role.OWNER for m, p in [
        ("GET", ""), ("POST", "/invites"), ("DELETE", "/invites/{invite_id}"),
        ("PATCH", "/members/{user_id}"), ("DELETE", "/members/{user_id}")]},
    ("POST", "/api/v1/import/{kind}"): Role.OWNER,
    ("POST", "/api/v1/import/articles"): Role.OWNER,
    ("GET", "/api/v1/widget"): Role.OWNER, ("PUT", "/api/v1/widget"): Role.OWNER,
    ("POST", "/api/v1/widget/rotate-key"): Role.OWNER, ("GET", "/api/v1/crawl"): Role.OWNER, ("PUT", "/api/v1/crawl"): Role.OWNER,
    ("POST", "/api/v1/crawl/run"): Role.OWNER, ("GET", "/api/v1/export/{kind}.csv"): Role.OWNER,
    ("GET", "/plans"): V, ("GET", "/tickets"): V, ("GET", "/tickets/{ticket_id}"): V,
    ("POST", "/tickets/{ticket_id}/update"): AG, ("POST", "/tickets/{ticket_id}/notes"): AG,
    ("POST", "/tickets/{ticket_id}/drafts/{message_id}/edit"): AG,
    ("POST", "/tickets/{ticket_id}/drafts/{message_id}/approve"): AP,
    ("GET", "/articles"): V, ("GET", "/articles/new"): V, ("GET", "/articles/{article_id}"): V,
    ("GET", "/articles/{article_id}/edit"): V,
    ("POST", "/articles/new"): AG, ("POST", "/articles/{article_id}/edit"): AG,
    ("GET", "/agent"): V, ("POST", "/agent/runs"): AG, ("GET", "/agent/runs/{run_id}"): V,
    ("POST", "/agent/actions/{action_id}/{decision}"): AP,
    # Oturum ister ama rol değil (şirket seçimi, çıkış): her üye.
    ("GET", "/select-tenant"): V, ("POST", "/select-tenant"): V, ("POST", "/logout"): V,
}


def _url(path: str) -> str:
    def fill(m):
        name = m.group(1)
        return {"run_id": str(uuid.uuid4()), "action_id": str(uuid.uuid4()), "delivery_id": str(uuid.uuid4()), "kind": "plans",
                "decision": "approve"}.get(name, "1")
    return re.sub(r"\{([^}]+)\}", fill, path)


def _send(c, method, path):
    url = _url(path)
    if path.startswith("/api/"):
        return c.request(method, url, json={}, follow_redirects=False)
    return c.request(method, url, data={"csrf_token": "x", "tenant_id": "1"}, follow_redirects=False)


def test_every_route_has_min_role():
    assert ROUTES - PUBLIC == set(MIN_ROLE)


def test_route_list_is_complete():
    # API yolları openapi'de de var: modül listesi eksik kalırsa burada yakalanır.
    api = {(m.upper(), p) for p, ops in app.openapi()["paths"].items() for m in ops}
    assert api == {r for r in ROUTES if r[1].startswith("/api/")}
    # Panel router'ları şemada yok; uygulamaya dörtten fazla router eklenirse (api, auth, web, spa) matris eksik kalır.
    assert sum(type(r).__name__ == "_IncludedRouter" for r in app.routes) == 5  # + widget (5b)


@pytest.mark.parametrize(("method", "path"), sorted(set(MIN_ROLE)))
def test_every_route_requires_auth(anon_client, method, path):
    r = _send(anon_client, method, path)
    if path.startswith("/api/"):
        assert r.status_code == 401
    else:
        assert r.status_code == 303 and r.headers["location"] == "/login"


@pytest.mark.parametrize(("method", "path"), sorted(k for k, v in MIN_ROLE.items() if v != V))
def test_role_below_min_forbidden(as_role, method, path):
    below = next(r for r, rank in ROLE_RANK.items() if rank == ROLE_RANK[MIN_ROLE[(method, path)]] - 1)
    assert _send(as_role(below), method, path).status_code == 403
