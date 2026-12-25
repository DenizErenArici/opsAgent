from fastapi import APIRouter

from app.api.deps import SessionDep
from app.schemas.common import ApiResponse, ok
from app.schemas.customer import CustomerOut
from app.schemas.plan import PlanOut
from app.services import customers as service

router = APIRouter(prefix="/customers", tags=["customers"])


@router.get("/{customer_id}", response_model=ApiResponse[CustomerOut])
def get_customer(customer_id: int, s: SessionDep):
    c, plan = service.get_customer_and_plan(s, customer_id)
    return ok(CustomerOut(
        id=c.id, company_name=c.company_name, contact_name=c.contact_name,
        email=c.email, phone=c.phone, created_at=c.created_at,
        plan=PlanOut.model_validate(plan) if plan else None,
    ))
