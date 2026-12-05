from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class PlanOut(BaseModel):
    # from_attributes: SQLAlchemy nesnesinden (plan.code gibi) okuyarak model kurabilsin.
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    monthly_price: Decimal  # JSON'da "199.00" (string): float yuvarlama hatası olmaz
    invoice_limit: int | None  # None = sınırsız
    user_limit: int | None
    perks: str
