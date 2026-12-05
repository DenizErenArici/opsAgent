"""Müşteri işlemleri. Ajan aracı get_customer_plan da burayı çağıracak."""
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.tables import Customer, Plan
from app.repositories import customers as repo


def get_customer_with_plan(s: Session, customer_id: int) -> tuple[Customer, Plan]:
    customer = repo.get(s, customer_id)
    if customer is None:
        raise NotFoundError(f"Müşteri {customer_id} bulunamadı")
    plan = repo.active_plan(s, customer_id)
    if plan is None:
        # Seed ve plan değişikliği akışı bunu engeller; olursa veri bozuktur, sessiz geçmeyelim.
        raise NotFoundError(f"Müşteri {customer_id} için aktif abonelik yok")
    return customer, plan
