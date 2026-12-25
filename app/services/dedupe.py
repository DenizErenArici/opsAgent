"""Tekrar talep birleştirme (Aşama 5b, spec §6.4): aynı müşterinin son 7 gündeki açık taleplerinden biri
yeni gönderime çok benziyorsa yeni talep açılmaz (ajan kotası ve ekip iki kez aynı işi yapmaz).

Benzerlik embedding kosinüsü (Ollama qwen3-embedding:0.6b, RAG ile aynı model). Eşik tahmin değil:
eval/dedupe_eval.py ile eval/data/duplicate_pairs.json üzerinde ölçülür; yanlış birleştirme pahalı
(müşterinin ayrı sorunu kaybolur), bu yüzden hedef kesinlik >= 0,95.
"""
import logging
import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import TicketStatus
from app.models.tables import Ticket
from app.rag.embedder import get_embedder

log = logging.getLogger(__name__)

# Ölçüm 25 Aralık (eval/reports/dedupe-20261225-225258.txt, 44 çift, qwen3-embedding:0.6b): kesinlik 1,00 için en düşük
# eşik 0,78 ama en zor farklı çift 0,78; pay için 0,80 (duyarlılık 0,41: tekrarların çoğu yine ayrı talep olur,
# bedeli fazladan bir ajan çalışması). Küçük set: KNOWN_GAPS. FakeEmbedder (testler) aynı metinde 1,0 verir.
DUP_THRESHOLD = 0.80
WINDOW = timedelta(days=7)
MAX_CANDIDATES = 10
OPEN = (TicketStatus.OPEN, TicketStatus.IN_PROGRESS, TicketStatus.WAITING)


def ticket_text(subject: str, body: str) -> str:
    return f"{subject}\n{body}"


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def find_duplicate(s: Session, customer_id: int, text: str, *, now: datetime | None = None) -> Ticket | None:
    now = now or datetime.now(timezone.utc)
    candidates = s.scalars(select(Ticket).where(
        Ticket.customer_id == customer_id, Ticket.status.in_(OPEN), Ticket.created_at >= now - WINDOW)
        .order_by(Ticket.created_at.desc()).limit(MAX_CANDIDATES)).all()
    if not candidates:
        return None
    # shortcut: talep embedding'i saklanmaz, her gönderimde en fazla 10 talep yeniden kodlanır; hacim artarsa tickets.embedding.
    try:
        new, *old = get_embedder().embed_documents([text] + [ticket_text(t.subject, t.body) for t in candidates])
    except Exception:  # noqa: BLE001 — model kapalıysa kontrol atlanır, talep yine açılır
        log.warning("tekrar kontrolü atlandı (embedding hatası)", exc_info=True)
        return None
    score, best = max(((cosine(new, v), t) for v, t in zip(old, candidates)), key=lambda p: p[0])
    return best if score >= DUP_THRESHOLD else None
