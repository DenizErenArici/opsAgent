from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import MessageKind, Priority, TicketCategory, TicketStatus
from app.models.tables import Ticket


class TicketUpdate(BaseModel):
    status: TicketStatus | None = None
    priority: Priority | None = None

    @model_validator(mode="after")
    def at_least_one(self):
        # Boş PATCH sessizce "başarılı" dönmesin; istemci büyük ihtimalle bir şey unuttu.
        if self.status is None and self.priority is None:
            raise ValueError("status veya priority alanlarından en az biri gerekli")
        return self


class MessageCreate(BaseModel):
    kind: Literal["INTERNAL_NOTE", "DRAFT"]  # müşteri mesajı ve gönderilmiş cevap eklenemez
    author: str = Field(min_length=1, max_length=100)
    body: str = Field(min_length=1, max_length=10_000)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: MessageKind
    author: str
    body: str
    created_at: datetime


class TicketListItem(BaseModel):
    id: int
    customer_id: int
    company_name: str
    subject: str
    category: TicketCategory
    priority: Priority
    status: TicketStatus
    created_at: datetime

    @classmethod
    def from_ticket(cls, t: Ticket) -> "TicketListItem":
        return cls(id=t.id, customer_id=t.customer_id, company_name=t.customer.company_name,
                   subject=t.subject, category=t.category, priority=t.priority,
                   status=t.status, created_at=t.created_at)


class TicketCustomer(BaseModel):
    id: int
    company_name: str
    contact_name: str
    plan_code: str


class TicketDetail(TicketListItem):
    body: str  # güvenilmeyen veri: panelde düz metin olarak gösterilir
    customer: TicketCustomer
    messages: list[MessageOut]

    @classmethod
    def build(cls, t: Ticket, plan_code: str) -> "TicketDetail":
        base = TicketListItem.from_ticket(t).model_dump()
        return cls(
            **base,
            body=t.body,
            customer=TicketCustomer(id=t.customer.id, company_name=t.customer.company_name,
                                    contact_name=t.customer.contact_name, plan_code=plan_code),
            messages=[MessageOut.model_validate(m) for m in t.messages],
        )
