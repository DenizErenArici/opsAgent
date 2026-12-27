from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Url = Annotated[str, Field(min_length=8, max_length=500)]


Label = Annotated[str, Field(min_length=2, max_length=40)]


class ServerIn(BaseModel):
    label: Label
    url: Url
    auth: Literal["token", "none"]


class ServerPatch(BaseModel):
    label: Label | None = None
    url: Url | None = None
    active: bool | None = None


class ToolInfo(BaseModel):
    name: str
    description: str
    read_only: bool | None
    agent_name: str | None  # ajandaki ad (<sunucu>__<araç>); kurala uymazsa None: açılamaz


class ServerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str  # teknik ad (ajandaki araç öneki)
    label: str
    url: str
    auth: str
    token_version: int
    active: bool
    enabled_tools: list[str]
    tools: list[ToolInfo]
    last_checked_at: datetime | None
    last_error: str | None
    created_at: datetime


class ServerCreated(ServerOut):
    token: str | None  # sadece oluşturunca (token modunda); bir daha gösterilmez


class TokenOut(BaseModel):
    token: str


class ToolsIn(BaseModel):
    names: Annotated[list[str], Field(max_length=8)]
