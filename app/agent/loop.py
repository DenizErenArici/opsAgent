"""Ajan döngüsü: model -> araç -> model -> ... -> son cevap.

Araç kaydı (tools) şu biçimde bir sözlük:
    {"arac_adi": {"fn": fonksiyon, "description": "...", "parameters": {JSON Schema}}}
"""
import logging
import time
from dataclasses import asdict

from .adapters.base import Model, ToolCall

logger = logging.getLogger("opsagent.agent")


def tool_specs(tools: dict) -> list[dict]:
    """Modele gönderilecek kısım: fonksiyonun kendisi değil, sadece tarifi."""
    return [
        {"name": name, "description": t["description"], "parameters": t["parameters"]}
        for name, t in tools.items()
    ]


def execute_tool(call: ToolCall, tools: dict) -> dict:
    """Aracı çalıştırır. Hata olursa çökmez; hatayı modele geri verir."""
    tool = tools.get(call.name)
    if tool is None:
        return {"error": f"bilinmeyen araç: {call.name}"}
    try:
        return tool["fn"](**call.args)
    # Bilerek geniş: aracın hatası ne olursa olsun döngü çökmemeli, model hatayı görüp düzeltmeli.
    # Ayrıntı (SQL, iç yol) loga gider, modele ve kayda gitmez.
    except Exception as e:  # noqa: BLE001
        logger.exception("araç hatası: %s", call.name)
        return {"error": f"{type(e).__name__}: araç çalışırken beklenmeyen bir hata oluştu"}


def run_agent(question: str, model: Model, tools: dict, max_steps: int = 5):
    """Soruyu cevaplayana ya da adım limitine gelene kadar döner.

    Dönüş: (son cevap, adım logu). Her adımda latency_ms var: araç adımında modelin o kararı
    vermesi + aracın çalışması, son adımda modelin cevabı yazması.
    """
    messages = [{"role": "user", "content": question}]
    specs = tool_specs(tools)
    log = []

    for step in range(1, max_steps + 1):
        started = time.perf_counter()
        try:
            reply = model.generate(messages, specs)
        except Exception as e:  # noqa: BLE001 — model/ağ hatası (ör. 429): o ana kadarki kayıt korunur
            logger.exception("model hatası")
            log_entry = {"step": step, "type": "error", "error": f"{type(e).__name__}: {e}",
                         "latency_ms": _ms(started)}
            return None, [*log, log_entry]
        model_ms = _ms(started)

        # Araç çağrısı yoksa model işi bitirmiştir.
        if not reply.tool_calls:
            log.append({"step": step, "type": "final", "text": reply.text, "latency_ms": model_ms,
                        "model": reply.model, **_usage(reply)})
            return reply.text, log

        # Modelin isteğini geçmişe ekle, araçları çalıştır, sonuçları da ekle.
        messages.append({"role": "assistant",
                         "tool_calls": [asdict(c) for c in reply.tool_calls],
                         "raw": reply.raw})
        for i, call in enumerate(reply.tool_calls):
            started = time.perf_counter()
            result = execute_tool(call, tools)
            messages.append({"role": "tool", "name": call.name, "content": result})
            log.append({"step": step, "type": "tool", "name": call.name,
                        "args": call.args, "result": result, "model": reply.model,
                        # Modelin karar süresi ve kullanımı o turun ilk aracına yazılır (iki kez sayılmasın).
                        "latency_ms": _ms(started) + (model_ms if i == 0 else 0),
                        **(_usage(reply) if i == 0 else {})})

    log.append({"step": max_steps, "type": "stopped", "reason": "max_steps", "latency_ms": 0})
    return "Adım limitine ulaşıldı, cevap üretilemedi.", log


def _usage(reply) -> dict:
    return {"input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens,
            "cost_usd": reply.cost_usd}


def _ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
