"""Demo giden kutusu (app/services/outbox.py): demo şirketinin gönderilmeyen e-postaları ve webhook çağrıları.
Okuma, sadece OWNER (davet bağlantıları ve kodları içerir); RLS kiracıya böler (diğer kiracılarda boş liste)."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app.api.deps import SessionDep, require
from app.models.enums import Role
from app.models.tables import DemoOutbox
from app.schemas.common import ApiResponse, ok
from app.schemas.outbox import OutboxItem

router = APIRouter(tags=["outbox"], dependencies=[Depends(require(Role.OWNER))])


@router.get("/outbox", response_model=ApiResponse[list[OutboxItem]])
def list_outbox(s: SessionDep, limit: Annotated[int, Query(ge=1, le=100)] = 50):
    q = select(DemoOutbox).order_by(DemoOutbox.id.desc()).limit(limit)
    return ok([OutboxItem.model_validate(r) for r in s.scalars(q)])
