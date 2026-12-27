"""Kalite: eval karnesi + token/maliyet (app/services/quality.py)."""
from fastapi import APIRouter, Request

from app.api.deps import SessionDep
from app.schemas.common import ApiResponse, ok
from app.schemas.quality import QualityOut
from app.services import quality as quality_service

router = APIRouter(tags=["quality"])


@router.get("/quality", response_model=ApiResponse[QualityOut])
def get_quality(request: Request, s: SessionDep):
    # Kayıtla gelen şirket eval raporlarını görmez (deps.forbid_signup), sadece kendi maliyetini.
    return ok(QualityOut(**quality_service.quality(s, with_eval=request.state.principal.tenant_kind != "SIGNUP")))
