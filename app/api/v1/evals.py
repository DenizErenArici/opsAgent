"""Eval panosu: rapor listesi, rapor, vaka izi, karşılaştırma (salt okunur, girişli herkes)."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.api.deps import forbid_signup, get_session

from app.schemas.common import ApiResponse, ok
from app.schemas.evals import CaseTrace, CompareOut, EvalList, ReportOut
from app.services import eval_reports

# Veritabanı kullanılmaz ama kimlik oturumda çözülür: bağımlılık girişi zorunlu kılar (yol matrisi sınar).
router = APIRouter(prefix="/evals", tags=["evals"], dependencies=[Depends(get_session, scope="function"),
                                                              Depends(forbid_signup)])
Name = Annotated[str, Query(max_length=120)]


@router.get("/compare", response_model=ApiResponse[CompareOut])
def compare(a: Name, b: Name):
    return ok(eval_reports.compare(a, b))


@router.get("/reports/{name}", response_model=ApiResponse[ReportOut])
def get_report(name: str):
    return ok(eval_reports.report(name))


@router.get("/reports/{name}/cases/{case_id}/{repeat}", response_model=ApiResponse[CaseTrace])
def get_case(name: str, case_id: str, repeat: int):
    return ok(eval_reports.trace(name, case_id, repeat))


@router.get("/{kind}", response_model=ApiResponse[EvalList])
def list_reports(kind: Literal["agent", "search", "injection"]):
    return ok({"reports": eval_reports.list_reports(kind),
               "baseline": eval_reports.baseline() if kind == "agent" else None})
