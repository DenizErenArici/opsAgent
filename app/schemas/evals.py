"""Eval panosu cevapları (app/services/eval_reports.py)."""
from typing import Any

from pydantic import BaseModel


class ReportMeta(BaseModel):
    name: str
    kind: str
    created_at: str
    model: str
    label: str
    prompt_sha: str  # istem sürümü (eski raporlarda boş)
    repeats: int
    has_trace: bool
    case_set: str  # vaka kimliklerinin özeti; aynıysa raporlar kıyaslanabilir
    cases: int = 0  # farklı vaka sayısı (panelde vaka seti seçicisi)
    metrics: dict[str, float | None]


class EvalList(BaseModel):
    reports: list[ReportMeta]  # en yeni önce
    baseline: dict[str, float] | None  # sadece agent


class RowOut(BaseModel):
    id: str
    type: str | None
    task: str | None
    repeat: int | None
    failed: list[str] | None
    error: bool | None
    status: str | None
    failure_code: str | None
    steps: int | None
    latency_ms: int | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    model: str | None
    has_trace: bool


class ReportOut(BaseModel):
    meta: ReportMeta
    rows: list[RowOut]


class CaseTrace(BaseModel):
    meta: ReportMeta
    row: RowOut
    checks: dict[str, Any] | None  # güncel vaka dosyasından
    answer: str
    drafts: list[str]
    retrieved: list[str]
    trace: list[dict[str, Any]] | None  # iz kaydedilmeden önceki raporlarda None


class CaseDiff(BaseModel):
    id: str
    task: str
    a: bool | None  # None: vaka bu raporda yok
    b: bool | None


class CompareOut(BaseModel):
    a: ReportMeta
    b: ReportMeta
    metrics: dict[str, list[float | None]]
    by_type: dict[str, list[list[int] | None]]  # tür -> [A, B]; her biri [geçen, toplam]
    cases: list[CaseDiff]
