"""Genel bakış: React panelin ana ekranı (app/services/overview.py)."""
from typing import Literal

from fastapi import APIRouter

from app.api.deps import SessionDep
from app.models.enums import TicketCategory, TicketChannel
from app.schemas.common import ApiResponse, ok
from app.schemas.overview import OverviewOut
from app.services import overview as overview_service

router = APIRouter(tags=["overview"])


@router.get("/overview", response_model=ApiResponse[OverviewOut])
def get_overview(s: SessionDep, range: Literal["7", "30", "90", "all"] = "30",  # noqa: A002 (URL adı)
                 channel: TicketChannel | None = None, category: TicketCategory | None = None):
    return ok(OverviewOut(**overview_service.overview(s, None if range == "all" else int(range),
                                                      channel=channel, category=category)))
