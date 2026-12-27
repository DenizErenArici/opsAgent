"""Denetim kaydı ve oturum kimliği (Aşama 3 hazırlığı: React panel bunları okur)."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select

from app.core import config
from app.api.deps import SessionDep, require
from app.models.enums import Role
from app.models.tables import AuditEvent
from app.schemas.audit import AuditOut, MeOut
from app.schemas.common import ApiResponse, ok

router = APIRouter(tags=["audit"])


@router.get("/me", response_model=ApiResponse[MeOut])
def me(request: Request, s: SessionDep):
    p = request.state.principal
    return ok(MeOut(display=p.display, role=str(p.role), user_id=p.user_id, tenant_id=p.tenant_id,
                    tenant_name=p.tenant_name, tenant_kind=str(p.tenant_kind),
                    demo_urls=list(config.DEMO_EGRESS_ALLOW) if p.tenant_kind == "DEMO" else [],
                    csrf_token=p.csrf_token))


@router.get("/audit", response_model=ApiResponse[list[AuditOut]], dependencies=[Depends(require(Role.OWNER))])
def list_audit(s: SessionDep, target_type: Annotated[str | None, Query(max_length=32)] = None,
               actor: Annotated[str | None, Query(max_length=100)] = None,
               before_id: int | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    """Yeniden eskiye; sayfalama before_id ile (cursor: derin offset yavaş, 1c ölçümü).
    Sadece sahip: önce/sonra metinlerinde müşteri verisi olabilir (KVKK kararı açık, KNOWN_GAPS)."""
    q = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
    if target_type:
        q = q.where(AuditEvent.target_type == target_type)
    if actor:
        q = q.where(AuditEvent.actor == actor)
    if before_id:
        q = q.where(AuditEvent.id < before_id)
    return ok([AuditOut.model_validate(e) for e in s.scalars(q)])
