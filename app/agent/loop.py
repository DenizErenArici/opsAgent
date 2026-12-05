"""Ajan döngüsü: model -> araç -> model -> ... -> son cevap.

Araç kaydı (tools) şu biçimde bir sözlük:
    {"arac_adi": {"fn": fonksiyon, "description": "...", "parameters": {JSON Schema}}}
"""
from dataclasses import asdict

from .adapters.base import Model, ToolCall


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
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}


def run_agent(question: str, model: Model, tools: dict, max_steps: int = 5):
    """Soruyu cevaplayana ya da adım limitine gelene kadar döner.

    Dönüş: (son cevap, adım logu)
    """
    messages = [{"role": "user", "content": question}]
    specs = tool_specs(tools)
    log = []

    for step in range(1, max_steps + 1):
        reply = model.generate(messages, specs)

        # Araç çağrısı yoksa model işi bitirmiştir.
        if not reply.tool_calls:
            log.append({"step": step, "type": "final", "text": reply.text})
            return reply.text, log

        # Modelin isteğini geçmişe ekle, araçları çalıştır, sonuçları da ekle.
        messages.append({"role": "assistant",
                         "tool_calls": [asdict(c) for c in reply.tool_calls],
                         "raw": reply.raw})
        for call in reply.tool_calls:
            result = execute_tool(call, tools)
            messages.append({"role": "tool", "name": call.name, "content": result})
            log.append({"step": step, "type": "tool", "name": call.name,
                        "args": call.args, "result": result})

    log.append({"step": max_steps, "type": "stopped", "reason": "max_steps"})
    return "Adım limitine ulaşıldı, cevap üretilemedi.", log
