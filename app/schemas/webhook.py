import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Event = Literal["action.executed", "reply.approved", "webhook.test"]
Url = Annotated[str, Field(min_length=8, max_length=500)]


class EndpointIn(BaseModel):
    url: Url
    events: Annotated[list[Event], Field(min_length=1, max_length=3)]


class EndpointPatch(BaseModel):
    url: Url | None = None
    events: Annotated[list[Event], Field(min_length=1, max_length=3)] | None = None
    active: bool | None = None


class EndpointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    events: list[str]
    active: bool
    secret_version: int
    created_at: datetime


class EndpointCreated(EndpointOut):
    secret: str  # sadece oluşturunca; bir daha gösterilmez


class SecretOut(BaseModel):
    secret: str


class DeliveryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    endpoint_id: int
    event: str
    status: str
    attempts: int
    last_status_code: int | None
    last_error: str | None
    next_attempt_at: datetime | None
    delivered_at: datetime | None
    created_at: datetime
    payload: dict
