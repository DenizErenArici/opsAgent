"""Ollama embedding adaptörü. Ağ yok: httpx MockTransport sahte Ollama cevabı verir."""
import json

import httpx
import pytest

from app.rag.embedder import DIM, OllamaEmbedder


def _fake_ollama(seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append((request.url.path, body))
        return httpx.Response(200, json={"embeddings": [[0.1] * DIM for _ in body["input"]]})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_documents_are_sent_in_batches():
    seen = []
    e = OllamaEmbedder(url="http://ollama", model="qwen3-embedding:0.6b", client=_fake_ollama(seen))
    vectors = e.embed_documents([f"metin {i}" for i in range(40)])
    assert len(vectors) == 40 and len(vectors[0]) == DIM
    assert [len(b["input"]) for _, b in seen] == [32, 8]  # büyük listeler parça parça
    assert seen[0][0] == "/api/embed" and seen[0][1]["model"] == "qwen3-embedding:0.6b"


def test_query_gets_retrieval_instruction():
    # Qwen3 embedding: soru belgeden farklı kodlanır (görev talimatı ile).
    seen = []
    OllamaEmbedder(url="http://ollama", client=_fake_ollama(seen)).embed_query("iade süresi")
    sent = seen[0][1]["input"][0]
    assert sent.startswith("Instruct: ") and sent.endswith("Query:iade süresi")


def test_wrong_dimension_fails_clearly():
    # Yanlış model seçilirse (ör. 4b: 2560 boyut) DB'ye yazmadan anlaşılır hata.
    client = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"embeddings": [[0.1] * 2560]})))
    with pytest.raises(ValueError, match="1024"):
        OllamaEmbedder(url="http://ollama", client=client).embed_query("x")


def test_ollama_error_is_raised():
    client = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(404, json={"error": "model not found"})))
    with pytest.raises(httpx.HTTPStatusError):
        OllamaEmbedder(url="http://ollama", client=client).embed_documents(["x"])
