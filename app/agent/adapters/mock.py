"""Test ve geliştirme için sahte model. Ağ yok, kota yok, her çalıştırmada aynı sonuç."""
from .base import ModelReply


class MockModel:
    """Önceden yazılmış cevapları sırayla döndürür. Soruyu okumaz."""

    def __init__(self, script: list[ModelReply]):
        self._script = list(script)
        self.calls: list[list[dict]] = []  # Her çağrıda modele ne gönderildiğini saklar

    def generate(self, messages: list[dict], tools: list[dict]) -> ModelReply:
        self.calls.append(list(messages))
        if not self._script:
            raise RuntimeError("MockModel: senaryodaki cevaplar bitti")
        return self._script.pop(0)
