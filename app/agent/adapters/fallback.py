"""Yedekleme: modelleri sırayla dener (ör. Gemini kotası dolunca yerel Ollama).

Döngü bunu da sıradan bir Model gibi görür. Hangi modelin cevap verdiği ModelReply.model'de
taşınır ve agent_steps.model'e yazılır.
"""
import logging
from dataclasses import replace

from .base import ModelReply, model_name

logger = logging.getLogger("opsagent.agent")


class FallbackModel:
    def __init__(self, models: list):
        if not models:
            raise ValueError("en az bir model gerekli")
        self.models = list(models)
        self.model = ",".join(model_name(m) for m in self.models)  # run.model: denenen sıra

    def generate(self, messages: list[dict], tools: list[dict]) -> ModelReply:
        errors = []
        for i, m in enumerate(self.models):
            try:
                reply = m.generate(messages, tools)
            except Exception as e:  # noqa: BLE001 — her hata (kota, ağ, 5xx) sıradakine geçme sebebi
                logger.warning("model %s hata verdi, sıradaki deneniyor: %s", model_name(m), e,
                               exc_info=True)  # adaptör hatası yedeğin arkasında kaybolmasın
                errors.append(f"{model_name(m)}: {type(e).__name__}: {e}")
                continue
            # Düşen model bu run'da bir daha denenmez: Gemini her adımda ~40 sn yeniden denemeyle
            # vakit kaybetmesin, başka modelin araç çağrılarını içeren geçmişi de görmesin.
            # (Worker her iş için yeni FallbackModel kurar; sonraki run yine baştan başlar.)
            self.models = self.models[i:]
            return replace(reply, model=reply.model or model_name(m))
        raise RuntimeError("tüm modeller hata verdi: " + " | ".join(errors))
