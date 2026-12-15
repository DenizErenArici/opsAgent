"""Reranker: hibrit aramanın adaylarını "bu parça soruyu cevaplıyor mu?" sorusuyla yeniden sıralar.

Ayrı bir reranker modeli yok: ajanın yerel modeli (qwen3:8b) Ollama'da tek token üretir
(yes/no); puan = P(yes) / (P(yes) + P(no)), cevabın ilk token'ının logprob'larından.
Ollama'nın rerank ucu yok (12 Aralık, 0.40.21'de /api/rerank 404).

Ölçüm (DECISIONS #27): hit@5 0.87 -> 0.93, MRR 0.74 -> 0.86; arama başına +~1 sn (10 aday, sırayla).
Kapalıyken (RERANK_MODEL boş) arama hibrit sırayla çalışır: testler ve GPU'suz sunucu için.
"""
import os
from functools import lru_cache

import httpx

from app.core.ollama import yes_probability

SYSTEM = ('Judge whether the Document answers the Query (a customer question to a Turkish '
          'accounting software support team). Answer only "yes" or "no".')


class OllamaReranker:
    def __init__(self, model: str, url: str | None = None, client: httpx.Client | None = None):
        self.name = model
        self.url = url or os.environ.get("OLLAMA_URL", "http://localhost:11434")
        self.client = client or httpx.Client(timeout=60)

    def _p_yes(self, query: str, document: str) -> float:
        return yes_probability(self.client, self.url, self.name, SYSTEM,
                               f"<Query>: {query}\n<Document>: {document}")

    def score(self, query: str, documents: list[str]) -> list[float]:
        # shortcut: sırayla çağrı (~0.1 sn/aday). OLLAMA_NUM_PARALLEL > 1 ise paralel yapılabilir.
        return [self._p_yes(query, d) for d in documents]


@lru_cache(maxsize=1)
def get_reranker() -> OllamaReranker | None:
    model = os.environ.get("RERANK_MODEL", "").strip()
    return OllamaReranker(model) if model else None
