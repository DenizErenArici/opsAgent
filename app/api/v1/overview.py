"""Genel bakış: React panelin ana ekranı (app/services/overview.py)."""
from fastapi import APIRouter

from app.api.deps import SessionDep
from app.schemas.common import ApiResponse, ok
from app.schemas.overview import OverviewOut
from app.services import overview as overview_service

router = APIRouter(tags=["overview"])


@router.get("/overview", response_model=ApiResponse[OverviewOut])
def get_overview(s: SessionDep):
    return ok(OverviewOut(**overview_service.overview(s)))
