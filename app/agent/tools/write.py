"""Yazma araçları: taslak (onaysız, korumalı) ve onay gerektiren önerilerin argümanları.

Onaylı araçların kodu yok: kayıt defteri (app/agent/tools/__init__.py) onları sadece
app/services/actions.py::propose'a yönlendirir; kaydı değiştiren tek yol insanın approve()'u.
"""
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent import citations
from app.agent.claims import unbacked
from app.agent.tools.read import Status
from app.agent.untrusted import MARKER
from app.models.enums import ActionStatus, MessageKind
from app.models.tables import PendingAction
from app.services import tickets as tickets_service


class DraftReplyArgs(BaseModel):
    ticket_id: int
    body: str = Field(min_length=1, max_length=4000)


def draft_reply(s: Session, a: DraftReplyArgs) -> dict:
    m = tickets_service.add_message(s, a.ticket_id, kind=MessageKind.DRAFT, author="OpsAgent",
                                    body=a.body)
    return {"saved": True, "message_id": m.id, "note": "Taslak kaydedildi, müşteriye gönderilmedi."}


def _guarded_draft(run_id, calls=(), known_refs=()) -> Callable[[Session, DraftReplyArgs], dict]:
    """Taslak, bu run'da uygulanmamış bir işlemi yapılmış gibi anlatıyorsa kaydedilmez (app/agent/claims.py).
    Model hatayı okuyup düzeltir; injection modeli kandırsa da yanlış iddia müşteriye gitmez."""
    def fn(s: Session, a: DraftReplyArgs) -> dict:
        if MARKER.search(a.body):  # güvenilmeyen metin işaretleriyle kopyalanmış (app/agent/untrusted.py)
            return {"error": "Taslak kaydedilmedi: metinde veri işaretleri (<<veri ...>>) var; "
                             "müşteriye sadece kendi cevabını yaz."}
        executed = set(s.scalars(select(PendingAction.tool_name).where(
            PendingAction.run_id == run_id, PendingAction.status == ActionStatus.EXECUTED))) \
            if run_id else set()
        if found := unbacked(a.body, executed):
            phrases = ", ".join(f"'{p}'" for _, p in found)
            return {"error": f"Taslak kaydedilmedi: metin yapılmamış bir işlemi yapılmış gibi anlatıyor "
                             f"({phrases}). Bu run'da böyle uygulanmış bir işlem yok. Önerdiysen "
                             "'onaya sunuldu', yapamıyorsan 'temsilcimiz inceleyecek' gibi yaz; "
                             "taslağı düzeltip yeniden kaydet."}
        # Müşteriye giden metinde uydurma kaynak olmasın (app/agent/citations.py).
        if bad := citations.invalid(a.body, citations.allowed(calls, known_refs)):
            return {"error": f"Taslak kaydedilmedi: şu kaynaklar bu görevde getirilmedi: {', '.join(bad)}. "
                             "Sadece search_docs sonucundaki ref'i aynen yaz; talep numarası kaynak değildir. "
                             "Taslağı düzeltip yeniden kaydet."}
        return draft_reply(s, a)
    return fn


REASON = Field(min_length=5, max_length=500, description="Kullanıcıya gösterilecek gerekçe")


class UpdateStatusArgs(BaseModel):
    ticket_id: int
    status: Status
    reason: str = REASON


class ChangePlanArgs(BaseModel):
    customer_id: int
    plan_code: Literal["STARTER", "PRO", "ENTERPRISE"]
    reason: str = REASON

