"""Embedding adaptörü: metin -> vektör. Model değiştirmek = get_embedder() içinde tek satır.

Qwen3-Embedding-0.6B, Ollama üzerinden (ekran kartında). torch/transformers bilerek yok:
CUDA'lı torch'un DLL'lerini Windows Akıllı Uygulama Denetimi engelliyor; Ollama zaten
GPU'yu kullanıyor ve ajan modeli de orada. Embedding ayrı bir servis olunca web/worker
süreçleri 1,2 GB'lık modeli ayrı ayrı yüklemiyor.
"""
import math
import os
import re
import zlib
from functools import lru_cache

import httpx

DIM = 1024  # doc_chunks.embedding vector(1024) ile aynı olmalı
BATCH = 32  # tek istekte gönderilen metin sayısı


class OllamaEmbedder:
    # Ölçüm (6 Aralık, transformers ile aynı model; 10 ilgili + 4 ilgisiz Türkçe soru):
    # ilgili 0.57-0.82, tamamen alakasız 0.33-0.44, markalı ama kapsam dışı 0.57-0.60.
    # Eşik sadece alakasızı eler; "cevap burada mı" kararını parçaları okuyan model verir.
    min_score = 0.45
    # Sorgu belgeden farklı kodlanır: model "bu bir soru, cevabını içeren parçayı bul" bilir.
    task = "Given a customer support question, retrieve help center passages that answer it"

    def __init__(self, url: str | None = None, model: str | None = None,
                 client: httpx.Client | None = None):
        self.url = url or os.environ.get("OLLAMA_URL", "http://localhost:11434")
        self.name = model or os.environ.get("EMBEDDING_MODEL", "qwen3-embedding:0.6b")
        # İlk istek modeli GPU'ya yükler (birkaç saniye); zaman aşımı buna göre.
        self.client = client or httpx.Client(timeout=120)

    def _embed(self, texts: list[str]) -> list[list[float]]:
        r = self.client.post(f"{self.url}/api/embed", json={"model": self.name, "input": texts})
        r.raise_for_status()
        vectors = r.json()["embeddings"]
        if vectors and len(vectors[0]) != DIM:
            # Yanlış model (ör. 4b = 2560 boyut): DB'ye yazmadan önce anlaşılır hata.
            raise ValueError(f"{self.name} {len(vectors[0])} boyut döndü; şema {DIM} bekliyor")
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v for i in range(0, len(texts), BATCH) for v in self._embed(texts[i:i + BATCH])]

    def embed_query(self, text: str) -> list[float]:
        return self._embed([f"Instruct: {self.task}\nQuery:{text}"])[0]


class FakeEmbedder:
    """Testler için: kelime köklerinin (ilk 5 harf) karması. Hızlı, deterministik, model yok.
    Ortak kelimesi olan metinler benzer çıkar; anlam bilmez."""
    name = "fake"
    min_score = 0.15

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * DIM
        for word in re.findall(r"\w+", text.lower()):
            if len(word) > 2:
                v[zlib.crc32(word[:5].encode()) % DIM] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


@lru_cache(maxsize=1)
def get_embedder():
    return FakeEmbedder() if os.environ.get("EMBEDDER") == "fake" else OllamaEmbedder()
