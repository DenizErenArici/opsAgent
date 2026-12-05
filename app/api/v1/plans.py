from fastapi import APIRouter

from app.api.deps import SessionDep
from app.schemas.common import ApiResponse, ok
from app.schemas.plan import PlanOut
from app.services import plans as service

router = APIRouter(prefix="/plans", tags=["plans"])


@router.get("", response_model=ApiResponse[list[PlanOut]])
def list_plans(s: SessionDep):
    # ORM nesnesi burada, session açıkken Pydantic modeline çevrilir.
    return ok([PlanOut.model_validate(p) for p in service.list_plans(s)])
