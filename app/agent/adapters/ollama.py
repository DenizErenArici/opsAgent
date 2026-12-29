"""Ollama adaptörü: bizim mesaj formatımız <-> Ollama /api/chat. Yerel, ücretsiz, GPU'da.

Ollama'ya özel her şey bu dosyada. Döngü (loop.py) Ollama'yı bilmez.
"""
import json
import logging
import os
import re
from decimal import Decimal

import httpx

from app.agent.prompts import DEFAULT_SYSTEM
from app.core.config import ollama_options

from .base import ModelReply, ToolCall

THINK = re.compile(r"<think>.*?</think>\s*", re.DOTALL)
logger = logging.getLogger(__name__)
TEXT_CALL = re.compile(r"([A-Za-z_][\w.-]*)\s*(\{.*\})", re.DOTALL)


def text_call(text: str, tools: list[dict]) -> ToolCall | None:
    """qwen3:8b ara sıra çağrıyı <tool_call> etiketi olmadan düz metne yazar ('search_docs\n{...}');
    Ollama çözemez, content olarak döner. Metnin TAMAMI bu turdaki bir aracın adı + JSON nesnesiyse
    çağrıdır (gerçek cevap hiç böyle olmaz; yazma araçları yine sadece öneri üretir). DECISIONS #67."""
    m = TEXT_CALL.fullmatch(text)
    if not m or m.group(1) not in {t["name"] for t in tools}:
        return None
    try:
        args = json.loads(m.group(2))
    except ValueError:
        return None
    return ToolCall(m.group(1), args) if isinstance(args, dict) else None


class OllamaModel:
    def __init__(self, url: str | None = None, model: str | None = None,
                 system: str = DEFAULT_SYSTEM, client: httpx.Client | None = None):
        self.url = url or os.environ.get("OLLAMA_URL", "http://localhost:11434")
        self.model = model or os.environ.get("OLLAMA_MODEL", "qwen3:8b")
        self.system = system
        # İlk istek modeli diskten GPU'ya yükler (~80 sn); zaman aşımı buna göre.
        self.client = client or httpx.Client(timeout=300)

    def generate(self, messages: list[dict], tools: list[dict]) -> ModelReply:
        r = self.client.post(f"{self.url}/api/chat", json={
            "model": self.model,
            "messages": [{"role": "system", "content": self.system},
                         *(self._to_ollama(m) for m in messages)],
            "tools": [{"type": "function", "function": t} for t in tools],
            "stream": False,
            "think": False,  # Qwen3'ün uzun düşünme metni kapalı: 10 kat daha hızlı cevap
            "keep_alive": "30m",  # model GPU'da kalsın; her görevde yeniden yüklenmesin
            "options": ollama_options(),  # OLLAMA_NUM_GPU (bkz. config)
        })
        r.raise_for_status()
        msg = r.json()["message"]
        calls = [ToolCall(c["function"]["name"], dict(c["function"].get("arguments") or {}))
                 for c in msg.get("tool_calls") or []]
        text = THINK.sub("", msg.get("content") or "").strip()
        if not calls and (call := text_call(text, tools)):
            calls = [call]
            logger.warning("ollama: metne yazılmış araç çağrısı kurtarıldı: %s", call.name)
        body = r.json()
        # Yerel model: token sayılır (hız/kapasite için) ama maliyet 0.
        return ModelReply(text=None if calls else text, tool_calls=calls,
                          input_tokens=body.get("prompt_eval_count"),
                          output_tokens=body.get("eval_count"), cost_usd=Decimal(0))

    @staticmethod
    def _to_ollama(m: dict) -> dict:
        if m["role"] == "user":
            return {"role": "user", "content": m["content"]}
        if m["role"] == "assistant":
            return {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": c["name"], "arguments": c["args"]}} for c in m["tool_calls"]]}
        if m["role"] == "tool":
            # Ollama araç sonucunu metin ister.
            return {"role": "tool", "tool_name": m["name"],
                    "content": json.dumps(m["content"], ensure_ascii=False)}
        raise ValueError(f"bilinmeyen rol: {m['role']}")
