"""Embedding adaptörü: metin -> vektör. Model değiştirmek = get_embedder() içinde tek satır.

Qwen3-Embedding-0.6B yerel çalışır (kota yok, ağ sadece ilk indirmede). sentence-transformers
kullanmıyoruz: Python 3.15'te bağımlılıkları (scipy/sklearn) derleme istiyor; transformers yeterli.
"""
import math
import os
import re
import zlib
from functools import lru_cache
from pathlib import Path

LOCAL_DIR = Path(__file__).resolve().parents[2] / "models" / "qwen3-embedding-0.6b"
DIM = 1024  # doc_chunks.embedding vector(1024) ile aynı olmalı


class QwenEmbedder:
    name = "Qwen/Qwen3-Embedding-0.6B"
    # Ölçüm (6 Aralık, 10 ilgili + 4 ilgisiz Türkçe soru): ilgili 0.57-0.82, tamamen alakasız
    # (hava, pizza) 0.33-0.44, ama "Defterix'in CEO'su" gibi kapsam dışı ama markalı sorular 0.57-0.60.
    # Eşik sadece alakasızı eler; "cevap burada mı" kararını parçaları okuyan model verir.
    min_score = 0.45
    # Sorgu belgeden farklı kodlanır: model "bu bir soru, cevabını içeren parçayı bul" bilir.
    task = "Given a customer support question, retrieve help center passages that answer it"

    def __init__(self):
        import torch
        from transformers import AutoModel, AutoTokenizer

        self.torch = torch
        # Proje içindeki models/ klasöründe varsa oradan (kesintisiz indirme için), yoksa Hub'dan.
        source = str(LOCAL_DIR) if (LOCAL_DIR / "model.safetensors").exists() else self.name
        # padding_side="left": son token her satırda gerçek metnin son token'ı olur (havuzlama için).
        self.tok = AutoTokenizer.from_pretrained(source, padding_side="left")
        self.model = AutoModel.from_pretrained(source).eval()

    def _encode(self, texts: list[str]) -> list[list[float]]:
        with self.torch.no_grad():
            batch = self.tok(texts, padding=True, truncation=True, max_length=512,
                             return_tensors="pt")
            last = self.model(**batch).last_hidden_state[:, -1]  # son token havuzlama (Qwen3)
            return self.torch.nn.functional.normalize(last, p=2, dim=1).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v for i in range(0, len(texts), 16) for v in self._encode(texts[i:i + 16])]

    def embed_query(self, text: str) -> list[float]:
        return self._encode([f"Instruct: {self.task}\nQuery:{text}"])[0]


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


@lru_cache(maxsize=1)  # model bir kez yüklenir (~1,2 GB), sonra bellekte kalır
def get_embedder():
    return FakeEmbedder() if os.environ.get("EMBEDDER") == "fake" else QwenEmbedder()
