import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Address = Annotated[str, Field(min_length=3, max_length=200)]


class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=500)  # ajan kuralı buna bakarak seçer
    recipients: Annotated[list[Address], Field(min_length=1, max_length=5)]
    cc: Annotated[list[Address], Field(max_length=5)] = []
    active: bool = True


class RuleOut(RuleIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime


class TryIn(BaseModel):
    """Deneme maili: gerçek gelen posta bağlanana kadar panelden."""
    sender: Address
    sender_name: str = Field("", max_length=100)
    subject: str = Field("", max_length=200)
    body: str = Field(min_length=1, max_length=20_000)


class TryOut(BaseModel):
    ticket_id: int
    run_id: str | None  # None: ajan kotası dolu


class MailOut(BaseModel):
    """Gelen mail + durumu (mail_intake.inbox): iletme işleminin ya da görevin durumu, DRAFTED, NO_RULE, NO_RUN."""
    ticket_id: int
    sender: str
    sender_name: str
    subject: str
    body: str
    created_at: datetime
    state: str
    run_id: uuid.UUID | None
