"""Plan/müşteri CSV içe ve dışa aktarma (Aşama 5a), dosyadan makale. Sadece sahip: tüm müşteri listesi ve fiyatlar."""
from typing import Literal

from fastapi import APIRouter, Depends, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.api.deps import SessionDep, require
from app.core import ratelimit
from app.core.errors import InvalidInputError, TooManyRequestsError
from app.core.ratelimit import PostgresRateLimiter
from app.models.enums import Role
from app.rag import file_text
from app.schemas.common import ApiResponse, ok
from app.services import article_import, csv_io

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


class FileOut(BaseModel):
    name: str
    outcome: Literal["created", "updated", "unchanged", "error"]
    title: str
    paragraphs: int
    excerpt: str
    published: bool
    article_id: int | None
    message: str


class ArticleImportOut(BaseModel):
    files: list[FileOut]
    saved: bool


# İki içe aktarma da async değil: işlemci ve veritabanı beklemesi olay döngüsünü tutar, bütün siteyi durdururdu
# (FastAPI düz fonksiyonu iş parçacığında koşturur). Bu yol /import/{kind} yolundan önce tanımlı olmalı.
@router.post("/import/articles", response_model=ApiResponse[ArticleImportOut],
             max_body_size=article_import.MAX_FILES * file_text.MAX_BYTES + 1024 * 1024)
def import_articles(files: list[UploadFile], request: Request, s: SessionDep, dry_run: bool = True):
    if len(files) > article_import.MAX_FILES:
        raise InvalidInputError(f"Tek seferde en çok {article_import.MAX_FILES} dosya yüklenir.")
    limiter = PostgresRateLimiter(s)
    key = f"import-files:{request.state.principal.tenant_id}"
    if not all([limiter.hit(key, *ratelimit.IMPORT_FILES_PER_TENANT) for _ in files]):
        raise TooManyRequestsError("Çok fazla dosya yüklendi. Bir saat sonra yeniden deneyin.")
    data = [(f.filename or "dosya", f.file.read(file_text.MAX_BYTES + 1)) for f in files]
    results = article_import.import_files(s, data, dry_run=dry_run)
    return ok(ArticleImportOut(files=[FileOut(**vars(r)) for r in results],
                               saved=not dry_run and any(r.outcome in ("created", "updated") for r in results)))


@router.post("/import/{kind}", response_model=ApiResponse[ImportOut])
def import_csv(kind: Literal["plans", "customers"], file: UploadFile, request: Request, s: SessionDep,
               dry_run: bool = True):
    data = file.file.read(csv_io.MAX_BYTES + 1)  # sınırdan fazlası okunmaz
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
