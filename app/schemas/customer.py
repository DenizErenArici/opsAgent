from datetime import datetime

from pydantic import BaseModel

from app.schemas.plan import PlanOut


class CustomerOut(BaseModel):
    id: int
    company_name: str
    contact_name: str
    email: str
    phone: str | None
    created_at: datetime
    plan: PlanOut  # aktif plan
