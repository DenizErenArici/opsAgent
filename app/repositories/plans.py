"""Plan sorguları. Repository: sadece veritabanı erişimi, iş kuralı yok."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tables import Plan


def list_plans(s: Session) -> list[Plan]:
    return list(s.scalars(select(Plan).order_by(Plan.monthly_price)))
