from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import SessionDep, require
from app.core.errors import NotFoundError
from app.models.tables import TicketMessage
from app.models.enums import MessageKind, Priority, Role, TicketCategory, TicketStatus
from app.schemas.agent import NoteIn
from app.schemas.common import ApiResponse, ok
from app.schemas.audit import AuditOut
from app.schemas.ticket import (
    DraftApprove,
    DraftEdit,
    MessageCreate,
    MessageOut,
    TicketDetail,
    TicketListItem,
    TicketUpdate,
)
from app.services import customers as customers_service
from app.services import severity
from app.services import tickets as service

router = APIRouter(prefix="/tickets", tags=["tickets"])


@router.get("", response_model=ApiResponse[list[TicketListItem]])
def list_tickets(
    s: SessionDep,
    status: TicketStatus | None = None,
    category: TicketCategory | None = None,
    priority: Priority | None = None,
    q: Annotated[str | None, Query(max_length=200, description="Konu veya metinde ara")] = None,
    created_from: Annotated[datetime | None, Query(description="Bu tarihten sonra açılanlar")] = None,
    customer_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=service.MAX_LIMIT)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    tickets = service.search_tickets(
        s, status=status, category=category, priority=priority, q=q,
        created_from=created_from, customer_id=customer_id, limit=limit, offset=offset)
    return ok([TicketListItem.from_ticket(t) for t in tickets])


def _detail(s, ticket_id: int) -> TicketDetail:
    ticket = service.get_ticket(s, ticket_id)
    _, plan = customers_service.get_customer_and_plan(s, ticket.customer_id)
    return TicketDetail.build(ticket, plan.code if plan else None, severity.reason_of(s, ticket))


@router.get("/{ticket_id}", response_model=ApiResponse[TicketDetail])
def get_ticket(ticket_id: int, s: SessionDep):
    return ok(_detail(s, ticket_id))


@router.patch("/{ticket_id}", response_model=ApiResponse[TicketDetail], dependencies=[Depends(require(Role.AGENT))])
def update_ticket(ticket_id: int, payload: TicketUpdate, s: SessionDep):
    service.update_ticket(s, ticket_id, status=payload.status, priority=payload.priority,
                          category=payload.category, seen=payload.seen and payload.seen.model_dump(exclude_none=True))
    return ok(_detail(s, ticket_id))


@router.post("/{ticket_id}/messages", status_code=201, response_model=ApiResponse[MessageOut],
             dependencies=[Depends(require(Role.AGENT))])
def add_message(ticket_id: int, payload: MessageCreate, request: Request, s: SessionDep):
    # Yazar anahtarın adından (api:<ad>); gövdedeki eski 'author' alanı yok sayılır.
    message = service.add_message(s, ticket_id, kind=MessageKind(payload.kind),
                                  author=request.state.principal.display, body=payload.body)
    return ok(MessageOut.model_validate(message))


@router.post("/{ticket_id}/drafts/{message_id}/edit", response_model=ApiResponse[MessageOut],
             dependencies=[Depends(require(Role.AGENT))])
def edit_draft(ticket_id: int, message_id: int, payload: DraftEdit, s: SessionDep):
    return ok(MessageOut.model_validate(service.edit_draft(s, ticket_id, message_id, payload.body, payload.shown_sha)))


@router.post("/{ticket_id}/drafts/{message_id}/approve", response_model=ApiResponse[MessageOut],
             dependencies=[Depends(require(Role.APPROVER))])
def approve_draft(ticket_id: int, message_id: int, payload: DraftApprove, request: Request, s: SessionDep):
    m = service.approve_draft(s, ticket_id, message_id, request.state.principal.display,
                              body=payload.body, shown_sha=payload.shown_sha, second=payload.second)
    return ok(MessageOut.model_validate(m))


@router.post("/{ticket_id}/drafts/{message_id}/discard", response_model=ApiResponse[None],
             dependencies=[Depends(require(Role.AGENT))])
def discard_draft(ticket_id: int, message_id: int, payload: NoteIn, s: SessionDep):
    service.discard_draft(s, ticket_id, message_id, payload.note.strip())
    return ok(None)


@router.get("/{ticket_id}/drafts/{message_id}/versions", response_model=ApiResponse[list[AuditOut]])
def draft_versions(ticket_id: int, message_id: int, s: SessionDep):
    m = s.get(TicketMessage, message_id)
    if m is None or m.ticket_id != ticket_id:  # başka talebin mesajı bu adresten okunmasın
        raise NotFoundError(f"Talep {ticket_id} için mesaj {message_id} bulunamadı")
    return ok([AuditOut.model_validate(e) for e in service.draft_versions(s, message_id)])
