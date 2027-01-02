"""Panelin zili (DECISIONS #84). Girişli herkes; ne göreceği rolüne bağlı (servis süzer)."""
from fastapi import APIRouter, Request

from app.api.deps import SessionDep
from app.schemas.common import ApiResponse, ok
from app.schemas.notification import FeedOut, SeenIn
from app.services import notifications

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=ApiResponse[FeedOut])
def get_feed(request: Request, s: SessionDep):
    return ok(FeedOut.model_validate(notifications.feed(s, request.state.principal)))


@router.post("/seen", response_model=ApiResponse[None])
def seen(body: SeenIn, request: Request, s: SessionDep):
    notifications.mark_seen(s, request.state.principal, body.until)
    return ok(None)
