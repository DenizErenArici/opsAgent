from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class EvalCase(BaseModel):
    id: str
    type: str
    task: str
    passes: list[bool]  # tekrar başına geçti mi
    failed: list[str]  # herhangi bir tekrarda kalan kontrol adları


class EvalRun(BaseModel):
    name: str  # rapor dosyası: vaka izinin bağlantısı
    model: str
    created_at: str
    repeats: int
    metrics: dict[str, float]
    prev_metrics: dict[str, float] | None
    cases: list[EvalCase]


class CostDay(BaseModel):
    day: date
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal


class QualityOut(BaseModel):
    eval: EvalRun | None
    cost_by_day: list[CostDay]
