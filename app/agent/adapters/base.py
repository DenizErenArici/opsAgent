"""Model sözleşmesi: döngünün bildiği tek arayüz.

Mock / Gemini / Claude arasında geçiş = farklı bir Model nesnesi vermek.
"""
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class ToolCall:
    """Modelin 'şu aracı şu argümanlarla çalıştır' isteği."""
    name: str
    args: dict


@dataclass
class ModelReply:
    """Modelin tek bir cevabı: ya araç çağrıları ya da son metin."""
    text: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    # Sağlayıcıya özel ham cevap. Döngü buna dokunmaz, sadece geri taşır.
    # (Gemini, araç çağrısındaki "thought signature"ın aynen geri gönderilmesini istiyor.)
    raw: object = None


class Model(Protocol):
    def generate(self, messages: list[dict], tools: list[dict]) -> ModelReply: ...
