"""Ayarlar > Bilgi kaynağı (Aşama 5c). Sadece sahip: kiracının yardım merkezini tarar."""
from fastapi import APIRouter, Depends

from app.api.deps import SessionDep, require
from app.models.enums import Role
from app.schemas.common import ApiResponse, ok
from app.schemas.crawl import CrawlIn, CrawlOut, Queued
from app.services import crawler

router = APIRouter(prefix="/crawl", tags=["crawl"], dependencies=[Depends(require(Role.OWNER))])


@router.get("", response_model=ApiResponse[CrawlOut | None])
def get(s: SessionDep):
    src = crawler.get_source(s)
    return ok(CrawlOut.model_validate(src) if src else None)


@router.put("", response_model=ApiResponse[CrawlOut])
def put(body: CrawlIn, s: SessionDep):
    return ok(CrawlOut.model_validate(crawler.save_source(s, **body.model_dump())))


@router.post("/run", response_model=ApiResponse[Queued])
def run(s: SessionDep):
    crawler.run_now(s)
    return ok(Queued(queued=True))
