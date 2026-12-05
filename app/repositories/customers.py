from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tables import Customer, Plan, Subscription


def get(s: Session, customer_id: int) -> Customer | None:
    return s.get(Customer, customer_id)


def active_plan(s: Session, customer_id: int) -> Plan | None:
    # Aktif abonelik = ended_at boş olan satır (kısmi unique index tek olmasını garanti eder).
    return s.scalar(
        select(Plan)
        .join(Subscription, Subscription.plan_id == Plan.id)
        .where(Subscription.customer_id == customer_id, Subscription.ended_at.is_(None))
    )
