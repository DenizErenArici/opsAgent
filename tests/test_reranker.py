"""Faz D reranker: aday parçaları soruya göre yeniden sıralar; kapalı ya da erişilemezse arama düşmez."""
import math

import httpx
import pytest

from app.rag import reranker as rr
from app.services import docs


def _transport(yes_logprob: float, no_logprob: float, seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        top = [{"token": "yes", "logprob": yes_logprob}, {"token": "no", "logprob": no_logprob}]
        return httpx.Response(200, json={"logprobs": [{"top_logprobs": top}]})
    return httpx.MockTransport(handler)


def test_score_is_normalized_yes_probability():
    seen = []
    r = rr.OllamaReranker("qwen3:8b", client=httpx.Client(transport=_transport(
        math.log(0.6), math.log(0.2), seen)))
    assert r.score("soru", ["parça"]) == [pytest.approx(0.75)]  # 0.6 / (0.6 + 0.2)
    body = seen[0].read().decode()
    assert '"num_predict":1' in body.replace(" ", "") and "parça" in body


def test_no_yes_or_no_token_scores_zero():
    def handler(request):
        return httpx.Response(200, json={"logprobs": [{"top_logprobs": [{"token": "Hmm", "logprob": 0}]}]})
    r = rr.OllamaReranker("m", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert r.score("q", ["d"]) == [0.0]


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("RERANK_MODEL", raising=False)
    rr.get_reranker.cache_clear()
    assert rr.get_reranker() is None


class Reverse:
    """İlk adayı en düşük puanlar: sıra tersine dönmeli."""
    name = "reverse"

    def score(self, query, documents):
        return list(range(len(documents)))


class Down:
    name = "down"

    def score(self, query, documents):
        raise httpx.ConnectError("ollama kapalı")


@pytest.fixture
def indexed(db):
    docs.reindex_all(db)
    return db


def test_search_reorders_with_reranker(indexed, monkeypatch):
    plain = [r["slug"] for r in docs.search(indexed, "iade süresi ödeme fatura", k=10)]
    monkeypatch.setattr(docs, "get_reranker", lambda: Reverse())
    reranked = [r["slug"] for r in docs.search(indexed, "iade süresi ödeme fatura", k=10)]
    assert reranked == list(reversed(plain)) and len(plain) > 1


def test_reranker_outage_falls_back_to_hybrid_order(indexed, monkeypatch):
    plain = docs.search(indexed, "iade süresi", k=5)
    monkeypatch.setattr(docs, "get_reranker", lambda: Down())
    assert docs.search(indexed, "iade süresi", k=5) == plain


def test_malformed_reranker_response_falls_back(indexed, monkeypatch):
    # Eski Ollama logprobs döndürmez: KeyError aramayı düşürmemeli.
    def handler(request):
        return httpx.Response(200, json={"message": {"content": "yes"}})
    bad = rr.OllamaReranker("m", client=httpx.Client(transport=httpx.MockTransport(handler)))
    plain = docs.search(indexed, "iade süresi", k=5)
    monkeypatch.setattr(docs, "get_reranker", lambda: bad)
    assert docs.search(indexed, "iade süresi", k=5) == plain
