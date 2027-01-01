import uuid
from decimal import Decimal
from typing import Annotated, Literal
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, PlainSerializer

from app.models.enums import ActionStatus, Priority, RunStatus, StepType


class RunCreate(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    ticket_id: int | None = None  # talep sayfasından: run o talebe bağlanır, yazma araçları sadece ona

    @field_validator("question")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Görev boş olamaz")
        return v.strip()


class SuggestionOut(BaseModel):
    kind: Literal["status", "draft", "category"]  # cümleyi panel kurar (agent.suggest.<kind>)
    ticket_id: int
    priority: Priority


# Para JSON'da düz metin: Postgres sıfırı 0E-8 döndürür; float yuvarlama hatası da olmasın.
Usd = Annotated[Decimal, PlainSerializer(lambda v: format(v, "f"), return_type=str)]


class StepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    step_no: int
    type: StepType
    tool_name: str | None
    input: dict | None
    output: dict | None
    latency_ms: int | None
    model: str | None  # adımı yanıtlayan model (yedekleme varsa run.model'den farklı)
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: Usd | None  # ücretli katman fiyatıyla tahmin; None = bilinmiyor
    created_at: datetime


class Stamp(BaseModel):
    """Kim, ne zaman, neden (denetim kaydından)."""
    by: str
    at: datetime
    note: str | None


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
    external: bool  # kiracının sisteminde (Aşama 11)
    result: str | None  # dış sistemin cevabı
    undoable: bool  # uygulandı, panel içinde kaldı ve eski değeri kayıtlı
    undone: Stamp | None
    done_before: datetime | None  # aynı dış işlem daha önce uygulandıysa: fişte uyarı
    created_at: datetime
    # Onay kutusu için: neyi, hangi alanda, eski -> yeni
    target: str
    field: str
    old: str
    new: str


class Signal(BaseModel):
    """İz işareti (app/services/traces.py::signals): doğruluk değil, dikkat edilecek durum."""
    kind: str
    detail: str


class SourceOut(BaseModel):
    ref: str
    cited: bool
    stale: bool


class RequestOut(BaseModel):
    """Aynı mesajdaki ayrı bir istek (DECISIONS #64). cited boşsa panel "kaynak yok, kontrol et" der."""
    no: int
    text: str  # maskeli
    cited: list[str]  # bu isteğin aramasında gelen ve cevapta/taslakta atıf yapılan kaynaklar


class RunOut(BaseModel):
    id: uuid.UUID
    question: str
    model: str
    status: RunStatus
    answer: str | None
    created_at: datetime
    finished_at: datetime | None
    failure_code: str | None
    cancelled: Stamp | None
    ticket_id: int | None  # görevin bağlı olduğu talep
    started_by: str | None  # e-posta ya da "api:<ad>"; 1c öncesi run'larda boş
    # Adımların toplamı; hiçbir adımda bilgi yoksa None (mock ya da fiyatı bilinmeyen model).
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: Usd | None
    steps: list[StepOut]
    pending_actions: list[ActionOut]
    signals: list[Signal] = []
    sources: list[SourceOut] = []
    requests: list[RequestOut] = []
    # Dış MCP adımları için okunur ad: '<sunucu>__<araç>' → {server (görünen ad), tool, description}
    external_tools: dict[str, dict[str, str]] = {}


class DecisionOut(BaseModel):
    """Görev listesinde: önerinin kararı ve kararı veren (Aşama 1c)."""
    model_config = ConfigDict(from_attributes=True)

    tool_name: str
    status: ActionStatus
    decided_by: str | None
    decided_at: datetime | None


class RunSummary(BaseModel):
    """Görev listesi satırı (adımlar yok: liste hafif kalsın, ayrıntı /runs/{id})."""
    id: uuid.UUID
    question: str
    model: str
    status: RunStatus
    started_by: str | None
    created_at: datetime
    finished_at: datetime | None
    failure_code: str | None
    decisions: list[DecisionOut]
    # İz listesi (değerlendirme panosu): adım toplamları ve işaretler; adım yoksa None.
    steps: int = 0
    latency_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Usd | None = None
    signals: list[Signal] = []


class ResolveIn(BaseModel):
    """Sonucu belirsiz dış işlem: insan karşı sisteme baktı."""
    outcome: Literal["done", "not_done", "retry"]


class NoteIn(BaseModel):
    """İsteğe bağlı gerekçe: vazgeçme, geri alma, taslağı atma."""
    note: str = Field("", max_length=1000)


class CancelOut(BaseModel):
    """Vazgeçilen görevin yazıldığı haliyle metni: "Vazgeç ve düzenle" yeni görevi bununla başlatır."""
    question: str
    ticket_id: int | None


class RejectIn(BaseModel):
    note: str = Field(min_length=1, max_length=1000)

    @field_validator("note")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Ret gerekçesi boş olamaz")
        return v.strip()
