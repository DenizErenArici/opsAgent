"""Okuma araçları: talep arama/okuma, müşteri planı, plan listesi, doküman araması (RAG).

Servis katmanını çağırır; çıktılar kısa (liste araçları metin döndürmez). Kayıt: app/agent/tools/__init__.py.
"""
from datetime import date, datetime
from typing import Literal

import httpx
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import TR
from app.services import customers as customers_service
from app.services import docs as docs_service
from app.services import plans as plans_service
from app.services import tickets as tickets_service

Status = Literal["OPEN", "IN_PROGRESS", "WAITING", "RESOLVED"]
Category = Literal["BILLING", "PAYMENT", "INTEGRATION", "ACCOUNT", "OTHER"]
PriorityT = Literal["LOW", "MEDIUM", "HIGH"]

MAX_MESSAGES = 5  # get_ticket son 5 mesajı verir
MAX_TEXT = 1000  # tek bir metnin modele giden en fazla karakteri


def _plan_dict(p) -> dict:
    # null modele "bilinmiyor" gibi okunuyor (denetleyici "sınırsız" diyen taslağa itiraz etti, Aşama 4).
    unlimited = lambda v: "sınırsız" if v is None else v  # noqa: E731
    return {"code": p.code, "name": p.name, "monthly_price": str(p.monthly_price),
            "invoice_limit": unlimited(p.invoice_limit), "user_limit": unlimited(p.user_limit), "perks": p.perks}


# ---------- search_tickets ----------

class SearchTicketsArgs(BaseModel):
    status: Status | None = None
    category: Category | None = None
    priority: PriorityT | None = None
    q: str | None = Field(None, max_length=100, description="Konu veya metinde geçen kelime")
    created_from: date | None = Field(None, description="Bu tarihte ve sonra açılanlar (YYYY-MM-DD)")
    customer_id: int | None = None
    limit: int = Field(10, ge=1, le=20)


def search_tickets(s: Session, a: SearchTicketsArgs) -> dict:
    # Kullanıcının "3 Kasım'dan itibaren"i Türkiye günü; UTC gece yarısı 3 saat geç kalır.
    created = (datetime.combine(a.created_from, datetime.min.time(), tzinfo=TR)
               if a.created_from else None)
    rows = tickets_service.search_tickets(
        s, status=a.status, category=a.category, priority=a.priority, q=a.q,
        created_from=created, customer_id=a.customer_id, limit=a.limit + 1)
    return {
        "count": min(len(rows), a.limit),
        "has_more": len(rows) > a.limit,
        "tickets": [{"id": t.id, "subject": t.subject, "category": t.category,
                     "priority": t.priority, "status": t.status,
                     "created_at": t.created_at.date().isoformat(),
                     "customer_id": t.customer_id} for t in rows[:a.limit]],
    }


# ---------- get_ticket ----------

class TicketIdArgs(BaseModel):
    ticket_id: int


def get_ticket(s: Session, a: TicketIdArgs) -> dict:
    t = tickets_service.get_ticket(s, a.ticket_id)
    _, plan = customers_service.get_customer_and_plan(s, t.customer_id)
    return {
        "id": t.id, "subject": t.subject, "category": t.category, "priority": t.priority,
        "status": t.status, "created_at": t.created_at.date().isoformat(),
        "body": t.body[:MAX_TEXT],
        "customer": {"id": t.customer_id, "company_name": t.customer.company_name,
                     "plan_code": plan.code if plan else None},
        "messages": [{"kind": m.kind, "author": m.author, "body": m.body[:MAX_TEXT]}
                     for m in t.messages[-MAX_MESSAGES:]],
    }


# ---------- get_customer_plan / list_plans ----------

class CustomerIdArgs(BaseModel):
    customer_id: int


def get_customer_plan(s: Session, a: CustomerIdArgs) -> dict:
    c, plan = customers_service.get_customer_and_plan(s, a.customer_id)
    # None: aboneliksiz müşteri (widget'tan gelen yeni kişi); plan bilgisi uydurulmamalı.
    return {"customer_id": c.id, "company_name": c.company_name, "plan": _plan_dict(plan) if plan else None}


class NoArgs(BaseModel):
    pass


def list_plans(s: Session, _: NoArgs) -> dict:
    return {"plans": [_plan_dict(p) for p in plans_service.list_plans(s)]}


# ---------- search_docs (RAG) ----------

class SearchDocsArgs(BaseModel):
    query: str = Field(min_length=2, max_length=300, description="Doğal dilde soru veya konu")


MULTI_K = 2  # alt soru başına parça: 3 iken model kaynak yazmayı daha sık bıraktı (DECISIONS #62)


def search_docs(s: Session, a: SearchDocsArgs, extra: list[str] = (), found: dict | None = None) -> dict:
    """extra: müşteri metninin alt soruları (app/rag/decompose.py); modelin sorgusunun sonuçlarına eklenir.
    found: alt soru → aramasında gelen kaynaklar (tekrar ayıklanmadan; madde izlenebilirliği için)."""
    queries = list(dict.fromkeys([a.query, *extra]))
    results, seen = [], set()
    try:
        for q in queries:  # her konu kendi sorgusuyla: tek sorguda embedding baskın konuya kayıyordu (DECISIONS #58)
            hits = docs_service.search(s, q, docs_service.TOP_K if q == a.query else MULTI_K)
            if found is not None and q in extra:
                found[q] = [r["ref"] for r in hits]
            for r in hits:
                if r["ref"] not in seen:
                    seen.add(r["ref"])
                    results.append({**r, "query": q})
    except httpx.HTTPError:
        # Embedding servisi (Ollama) kapalı: doküman yok değil, arama yapılamadı. "Bulamadım" demek
        # temsilciye "böyle bir politika yok" dedirtir.
        return {"error": "Doküman araması şu an kullanılamıyor (arama servisine ulaşılamadı). "
                         "'Bulamadım' deme; aramanın yapılamadığını ve sonra tekrar denenmesini söyle."}
    if not results:
        return {"results": [], "note": "İlgili doküman yok. Tahmin etme; 'dokümanlarda bulamadım' de."}
    note = "Bu parçalar soruyu doğrudan cevaplamıyorsa tahmin etme; 'dokümanlarda bulamadım' de."
    if any(r.get("stale") for r in results):
        # Makale indekslendikten sonra değişti: eski parça yerine güncel metin geldi (docs.search).
        note += " stale=true olanlar makalenin güncel metnidir (indeks yenileniyor); onu esas al."
    return {"results": [{"ref": r["ref"], "content": r["content"][:MAX_TEXT],
                         **({"stale": True} if r.get("stale") else {})} for r in results],
            # Benzerlik "konu yakın" demek, "cevap burada" demek değil: kararı model okuyarak verir.
            "note": note}

