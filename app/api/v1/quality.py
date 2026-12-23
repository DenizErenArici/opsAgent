"""Kalite: eval karnesi + token/maliyet (app/services/quality.py)."""
from fastapi import APIRouter

from app.api.deps import SessionDep
from app.schemas.common import ApiResponse, ok
from app.schemas.quality import QualityOut
from app.services import quality as quality_service

router = APIRouter(tags=["quality"])


@router.get("/quality", response_model=ApiResponse[QualityOut])
def get_quality(s: SessionDep):
    return ok(QualityOut(**quality_service.quality(s)))
