"""Reranker: hibrit aramanın adaylarını "bu parça soruyu cevaplıyor mu?" sorusuyla yeniden sıralar.

Ayrı bir reranker modeli yok: ajanın yerel modeli (qwen3:8b) Ollama'da tek token üretir
(yes/no); puan = P(yes) / (P(yes) + P(no)), cevabın ilk token'ının logprob'larından.
Ollama'nın rerank ucu yok (12 Aralık, 0.40.21'de /api/rerank 404).

Ölçüm (DECISIONS #27): hit@5 0.87 -> 0.93, MRR 0.74 -> 0.86; arama başına +~1 sn (10 aday, sırayla).
Kapalıyken (RERANK_MODEL boş) arama hibrit sırayla çalışır: testler ve GPU'suz sunucu için.
"""
import math
import os
from functools import lru_cache

import httpx

SYSTEM = ('Judge whether the Document answers the Query (a customer question to a Turkish '
          'accounting software support team). Answer only "yes" or "no".')


class OllamaReranker:
    def __init__(self, model: str, url: str | None = None, client: httpx.Client | None = None):
        self.name = model
        self.url = url or os.environ.get("OLLAMA_URL", "http://localhost:11434")
        self.client = client or httpx.Client(timeout=60)

    def _p_yes(self, query: str, document: str) -> float:
        r = self.client.post(f"{self.url}/api/chat", json={
            "model": self.name, "stream": False, "think": False,
            "logprobs": True, "top_logprobs": 10,  # yes ve no'nun ikisi de görünsün diye geniş
            "options": {"num_predict": 1, "temperature": 0},  # tek token: metin üretmiyor
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": f"<Query>: {query}\n<Document>: {document}"}]})
        r.raise_for_status()
        top = r.json()["logprobs"][0]["top_logprobs"]

        def p(word):  # "yes", "Yes", " yes" aynı cevap
            return sum(math.exp(t["logprob"]) for t in top if t["token"].strip().lower() == word)
        yes, no = p("yes"), p("no")
        return yes / (yes + no) if yes + no else 0.0  # ikisi de yoksa: cevap vermedi, en alta

    def score(self, query: str, documents: list[str]) -> list[float]:
        # shortcut: sırayla çağrı (~0.1 sn/aday). OLLAMA_NUM_PARALLEL > 1 ise paralel yapılabilir.
        return [self._p_yes(query, d) for d in documents]


@lru_cache(maxsize=1)
def get_reranker() -> OllamaReranker | None:
    model = os.environ.get("RERANK_MODEL", "").strip()
    return OllamaReranker(model) if model else None
