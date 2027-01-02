"""İş kuyruğu (Aşama 7). Liste girişli herkese açık; üstlenmek ve görevi kapatmak temsilciden başlar."""
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.deps import SessionDep, require
from app.core.auth import Principal
from app.models.enums import Role
from app.schemas.common import ApiResponse, ok
from app.schemas.work_queue import BoardOut, ClaimIn, Kind
from app.services import work_queue

router = APIRouter(prefix="/queue", tags=["queue"])
Agent = Annotated[Principal, Depends(require(Role.AGENT))]


@router.get("", response_model=ApiResponse[BoardOut])
def get_board(request: Request, s: SessionDep):
    return ok(BoardOut.model_validate(work_queue.board(s, request.state.principal)))


@router.put("/{kind}/{ref}/claim", response_model=ApiResponse[None])
def claim(kind: Kind, ref: str, body: ClaimIn, s: SessionDep, p: Agent):
    work_queue.claim(s, p, kind, ref, take_over=body.take_over)
    return ok(None)


@router.delete("/{kind}/{ref}/claim", response_model=ApiResponse[None])
def release(kind: Kind, ref: str, s: SessionDep, p: Agent):
    work_queue.release(s, p, kind, ref)
    return ok(None)


@router.post("/run/{ref}/close", response_model=ApiResponse[None])
def close_run(ref: str, s: SessionDep, p: Agent):
    work_queue.close_run(s, p, ref)
    return ok(None)
