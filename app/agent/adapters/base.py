"""Model sözleşmesi: döngünün bildiği tek arayüz.

Mock / Gemini / Claude arasında geçiş = farklı bir Model nesnesi vermek.
"""
from dataclasses import dataclass, field
from decimal import Decimal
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
    # Cevabı hangi model üretti. FallbackModel doldurur; boşsa run'ın modeli geçerlidir.
    model: str | None = None
    # Bu çağrının kullanımı. Maliyeti adaptör hesaplar (hangi modelin ücretli olduğunu o bilir);
    # None = bilinmiyor (mock ya da fiyatı tabloda olmayan model).
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Decimal | None = None


def model_name(model) -> str:
    """Kayda yazılan ad: adaptörün model adı (gemini-..., qwen3:8b) ya da sınıf adı."""
    return getattr(model, "model", None) or type(model).__name__


class Model(Protocol):
    def generate(self, messages: list[dict], tools: list[dict]) -> ModelReply: ...
