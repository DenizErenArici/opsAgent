from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import SessionDep, require
from app.models.enums import MessageKind, Priority, Role, TicketCategory, TicketStatus
from app.schemas.common import ApiResponse, ok
from app.schemas.ticket import (
    MessageCreate,
    MessageOut,
    TicketDetail,
    TicketListItem,
    TicketUpdate,
)
from app.services import customers as customers_service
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
    _, plan = customers_service.get_customer_with_plan(s, ticket.customer_id)
    return TicketDetail.build(ticket, plan.code)


@router.get("/{ticket_id}", response_model=ApiResponse[TicketDetail])
def get_ticket(ticket_id: int, s: SessionDep):
    return ok(_detail(s, ticket_id))


@router.patch("/{ticket_id}", response_model=ApiResponse[TicketDetail], dependencies=[Depends(require(Role.AGENT))])
def update_ticket(ticket_id: int, payload: TicketUpdate, s: SessionDep):
    service.update_ticket(s, ticket_id, status=payload.status, priority=payload.priority)
    return ok(_detail(s, ticket_id))


@router.post("/{ticket_id}/messages", status_code=201, response_model=ApiResponse[MessageOut],
             dependencies=[Depends(require(Role.AGENT))])
def add_message(ticket_id: int, payload: MessageCreate, request: Request, s: SessionDep):
    # Yazar anahtarın adından (api:<ad>); gövdedeki eski 'author' alanı yok sayılır.
    message = service.add_message(s, ticket_id, kind=MessageKind(payload.kind),
                                  author=request.state.principal.display, body=payload.body)
    return ok(MessageOut.model_validate(message))
