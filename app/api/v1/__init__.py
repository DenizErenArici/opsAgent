from fastapi import APIRouter

from . import agent, articles, audit, customers, overview, plans, quality, tickets

api_router = APIRouter()
api_router.include_router(plans.router)
api_router.include_router(customers.router)
api_router.include_router(tickets.router)
api_router.include_router(articles.router)
api_router.include_router(agent.router)
api_router.include_router(audit.router)
api_router.include_router(overview.router)
api_router.include_router(quality.router)
