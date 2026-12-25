"""Plan/müşteri CSV içe ve dışa aktarma (Aşama 5a). Sadece sahip: tüm müşteri listesi ve fiyatlar."""
from typing import Literal

from fastapi import APIRouter, Depends, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.api.deps import SessionDep, require
from app.models.enums import Role
from app.schemas.common import ApiResponse, ok
from app.services import csv_io

router = APIRouter(tags=["data"], dependencies=[Depends(require(Role.OWNER))])


class RowErrorOut(BaseModel):
    row: int
    message: str


class ImportOut(BaseModel):
    created: int
    updated: int
    unchanged: int
    errors: list[RowErrorOut]
    saved: bool  # dry_run değil ve hata yok


@router.post("/import/{kind}", response_model=ApiResponse[ImportOut])
async def import_csv(kind: Literal["plans", "customers"], file: UploadFile, request: Request, s: SessionDep,
                     dry_run: bool = True):
    data = await file.read(csv_io.MAX_BYTES + 1)  # sınırdan fazlası okunmaz
    if kind == "plans":
        r = csv_io.import_plans(s, data, dry_run=dry_run)
    else:
        r = csv_io.import_customers(s, data, dry_run=dry_run, changed_by=request.state.principal.display[:100])
    return ok(ImportOut(created=r.created, updated=r.updated, unchanged=r.unchanged, saved=not dry_run and not r.errors,
                        errors=[RowErrorOut(row=n, message=m) for n, m in r.errors[:200]]))


@router.get("/export/{kind}.csv")
def export_csv(kind: Literal["plans", "customers"], s: SessionDep):
    lines = csv_io.export_plans(s) if kind == "plans" else csv_io.export_customers(s)
    return StreamingResponse(lines, media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{kind}.csv"'})
