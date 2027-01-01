from fastapi import APIRouter

from . import (agent, articles, audit, crawl, customers, data_io, evals, mail_rules, mcp_servers, outbox, overview, plans, quality, team,
               tickets, webhooks, widget)

api_router = APIRouter()
api_router.include_router(plans.router)
api_router.include_router(customers.router)
api_router.include_router(tickets.router)
api_router.include_router(articles.router)
api_router.include_router(agent.router)
api_router.include_router(audit.router)
api_router.include_router(overview.router)
api_router.include_router(quality.router)
api_router.include_router(evals.router)
api_router.include_router(webhooks.router)
api_router.include_router(data_io.router)
api_router.include_router(widget.router)
api_router.include_router(crawl.router)
api_router.include_router(mcp_servers.router)
api_router.include_router(mail_rules.router)
api_router.include_router(mail_rules.inbox_router)
api_router.include_router(team.router)
api_router.include_router(outbox.router)
