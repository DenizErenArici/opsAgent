"""Model fiyatları: USD / 1 milyon token (girdi, çıktı). Maliyet adım yazılırken hesaplanıp
kaydedilir; fiyat sonradan değişse de geçmiş run'lar o günkü fiyatla kalır.

Ücretsiz katmanda kullansak da kaydedilen değer "ücretli katmanda ne tutardı": canlıya
alma ve model karşılaştırması (Faz F) için gereken sayı bu.

Kaynak: https://aistudio.google.com/docs/pricing (ai.google.dev/gemini-api/docs/pricing
yönlendiriyor), Standard katman, metin girdisi; okuma tarihi 2026-12-11.
- gemini-3.5-flash-lite: $0.30 girdi / $2.50 çıktı (sayfada birebir okundu)
- gemini-2.5-flash-lite: $0.10 / $0.40 (sayfanın bu kısmı özet olarak okundu; tekrar doğrula)
Yerel modeller (Ollama) fiyatlanmaz: adaptör maliyeti 0 verir.
"""
from decimal import Decimal

PER_MILLION = {
    "gemini-3.5-flash-lite": (Decimal("0.30"), Decimal("2.50")),
    "gemini-2.5-flash-lite": (Decimal("0.10"), Decimal("0.40")),
}


def cost_usd(model: str, input_tokens: int | None, output_tokens: int | None) -> Decimal | None:
    """Bilinmeyen model ya da token sayısı yoksa None: 'bedava' (0) sayılıp toplamı düşürmesin."""
    price = PER_MILLION.get(model)
    if price is None or input_tokens is None or output_tokens is None:
        return None
    return (price[0] * input_tokens + price[1] * output_tokens) / 1_000_000
