import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import ActionStatus, RunStatus, StepType


class RunCreate(BaseModel):
    question: str = Field(min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Görev boş olamaz")
        return v.strip()


class StepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    step_no: int
    type: StepType
    tool_name: str | None
    input: dict | None
    output: dict | None
    latency_ms: int | None
    model: str | None  # adımı yanıtlayan model (yedekleme varsa run.model'den farklı)
    created_at: datetime


class ActionOut(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    tool_name: str
    args: dict
    reason: str
    status: ActionStatus
    decided_by: str | None
    decided_at: datetime | None
    decision_note: str | None
    created_at: datetime
    # Onay kutusu için: neyi, hangi alanda, eski -> yeni
    target: str
    field: str
    old: str
    new: str


class RunOut(BaseModel):
    id: uuid.UUID
    question: str
    model: str
    status: RunStatus
    answer: str | None
    created_at: datetime
    finished_at: datetime | None
    steps: list[StepOut]
    pending_actions: list[ActionOut]


class ApproveIn(BaseModel):
    decided_by: str = Field(min_length=1, max_length=100)


class RejectIn(ApproveIn):
    note: str = Field(min_length=1, max_length=1000)

    @field_validator("note")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Ret gerekçesi boş olamaz")
        return v.strip()
