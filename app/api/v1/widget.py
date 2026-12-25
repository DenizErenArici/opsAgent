"""Ayarlar > Widget (Aşama 5b). Sadece sahip: kiracının sitesine gömülen formu açar/kapatır."""
from fastapi import APIRouter, Depends

from app.api.deps import SessionDep, require
from app.models.enums import Role
from app.schemas.common import ApiResponse, ok
from app.schemas.widget import WidgetIn, WidgetOut
from app.services import widget

router = APIRouter(prefix="/widget", tags=["widget"], dependencies=[Depends(require(Role.OWNER))])


def _out(cfg) -> WidgetOut:
    return WidgetOut.model_validate(cfg).model_copy(update={"snippet": widget.snippet(cfg)})


@router.get("", response_model=ApiResponse[WidgetOut])
def get(s: SessionDep):
    return ok(_out(widget.get_config(s)))


@router.put("", response_model=ApiResponse[WidgetOut])
def put(body: WidgetIn, s: SessionDep):
    return ok(_out(widget.update_config(s, **body.model_dump())))


@router.post("/rotate-key", response_model=ApiResponse[WidgetOut])
def rotate(s: SessionDep):
    return ok(_out(widget.rotate_key(s)))
