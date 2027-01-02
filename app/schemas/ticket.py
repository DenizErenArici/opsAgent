from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from app.models.enums import MessageKind, Priority, TicketCategory, TicketChannel, TicketStatus
from app.models.tables import Ticket


class TicketSeen(BaseModel):
    """Panelin ekranda gösterdiği değerler: bu arada değişen alan eski sayfadan ezilmesin."""
    status: TicketStatus | None = None
    priority: Priority | None = None
    category: TicketCategory | None = None


class TicketUpdate(BaseModel):
    status: TicketStatus | None = None
    priority: Priority | None = None
    category: TicketCategory | None = None

    seen: TicketSeen | None = None

    @model_validator(mode="after")
    def at_least_one(self):
        # Boş PATCH sessizce "başarılı" dönmesin; istemci büyük ihtimalle bir şey unuttu.
        if self.status is None and self.priority is None and self.category is None:
            raise ValueError("status, priority veya category alanlarından en az biri gerekli")
        return self


class MessageCreate(BaseModel):
    kind: Literal["INTERNAL_NOTE", "DRAFT"]  # müşteri mesajı ve gönderilmiş cevap eklenemez
    body: str = Field(min_length=1, max_length=10_000)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: MessageKind
    author: str
    body: str
    created_at: datetime
    review: dict | None = None  # denetleyen ajanın kararı (Aşama 4)

    @computed_field
    @property
    def body_sha(self) -> str:
        """Onay isteğinin shown_sha değeri (SHA-256): tarayıcıda hesaplanmaz; onaylayan gördüğü sürümü bununla bildirir."""
        from app.services.tickets import body_sha
        return body_sha(self.body)


class DraftEdit(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    shown_sha: str | None = Field(None, max_length=64)  # düzenlemeye başlanan sürüm

    @field_validator("body")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Taslak boş olamaz")
        return v.strip()


class DraftApprove(BaseModel):
    # Onaylayan gördüğünü onaylar: gösterilen sürümün SHA-256 özeti (değiştiyse 409) ve varsa düzelttiği metin.
    body: str | None = Field(None, max_length=4000)
    shown_sha: str | None = Field(None, max_length=64)
    second: bool = False  # talebe bu arada başka cevap onaylandıysa yine de onayla


class TicketListItem(BaseModel):
    id: int
    customer_id: int
    company_name: str
    subject: str
    category: TicketCategory
    priority: Priority
    status: TicketStatus
    created_at: datetime
    channel: TicketChannel = TicketChannel.SEED

    @classmethod
    def from_ticket(cls, t: Ticket) -> "TicketListItem":
        return cls(id=t.id, customer_id=t.customer_id, company_name=t.customer.company_name,
                   subject=t.subject, category=t.category, priority=t.priority,
                   status=t.status, created_at=t.created_at, channel=t.channel)


class TicketCustomer(BaseModel):
    id: int
    company_name: str
    contact_name: str
    plan_code: str | None  # None: aboneliksiz müşteri


class TicketDetail(TicketListItem):
    body: str  # güvenilmeyen veri: panelde düz metin olarak gösterilir
    customer: TicketCustomer
    messages: list[MessageOut]
    priority_reason: str | None = None  # önceliği model koyduysa sebebi (services/severity.py)

    @classmethod
    def build(cls, t: Ticket, plan_code: str | None, priority_reason: str | None = None) -> "TicketDetail":
        base = TicketListItem.from_ticket(t).model_dump()
        return cls(
            **base,
            body=t.body,
            customer=TicketCustomer(id=t.customer.id, company_name=t.customer.company_name,
                                    contact_name=t.customer.contact_name, plan_code=plan_code),
            messages=[MessageOut.model_validate(m) for m in t.messages],
            priority_reason=priority_reason,
        )
