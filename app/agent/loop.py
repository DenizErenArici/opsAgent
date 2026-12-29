"""Ajan döngüsü: model -> araç -> model -> ... -> son cevap.

Araç kaydı (tools) şu biçimde bir sözlük:
    {"arac_adi": {"fn": fonksiyon, "description": "...", "parameters": {JSON Schema}}}
"""
import logging
import time
from collections.abc import Callable
from dataclasses import asdict

from . import citations
from .adapters.base import Model, ToolCall

logger = logging.getLogger("opsagent.agent")

MAX_CITE_REJECTIONS = 2  # sonra uydurma atıf silinir: her ret bir adım ve bir model çağrısı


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


def run_agent(question: str, model: Model, tools: dict, max_steps: int = 5, must_draft: bool = False,
              on_step: Callable[[dict], None] | None = None):
    """Soruyu cevaplayana ya da adım limitine gelene kadar döner.

    Dönüş: (son cevap, adım logu). Her adımda latency_ms var: araç adımında modelin o kararı
    vermesi + aracın çalışması, son adımda modelin cevabı yazması.
    must_draft: görev taslak istiyor; draft_reply başarıyla çalışmadan biten cevap bir kez geri çevrilir
    (eval k01: model taslağı cevaba yazıp kaydetmiyordu).
    on_step: her adım biter bitmez çağrılır (kalıcı iz, canlı ilerleme); hatası döngüyü durdurur.
    """
    messages = [{"role": "user", "content": question}]
    specs = tool_specs(tools)
    log = []
    calls = []  # (araç, sonuç): son cevaptaki kaynaklar bunlara karşı doğrulanır (app/agent/citations.py)
    rejections = 0
    draft_nudged = False

    def record(entry: dict) -> None:
        log.append(entry)
        if on_step:
            on_step(entry)

    for step in range(1, max_steps + 1):
        started = time.perf_counter()
        try:
            reply = model.generate(messages, specs)
        except Exception as e:  # noqa: BLE001 — model/ağ hatası (ör. 429): o ana kadarki kayıt korunur
            logger.exception("model hatası")
            record({"step": step, "type": "error", "error": f"{type(e).__name__}: {e}",
                    "latency_ms": _ms(started)})
            return None, log
        model_ms = _ms(started)

        # Araç çağrısı yoksa model işi bitirmiştir.
        if not reply.tool_calls:
            text = reply.text
            ok = citations.allowed(calls, citations.cited(question))
            if bad := citations.invalid(text or "", ok):
                if rejections < MAX_CITE_REJECTIONS:
                    rejections += 1
                    record({"step": step, "type": "rejected", "text": text, "latency_ms": model_ms,
                            "reason": f"getirilmemiş kaynak: {', '.join(bad)}", "model": reply.model,
                            **_usage(reply)})
                    refs = [r["ref"] for n, out in calls if n == "search_docs" and isinstance(out, dict)
                            for r in out.get("results", []) if isinstance(r, dict) and "ref" in r]
                    messages.append({"role": "user", "content": f"Önceki cevabın: {text}\n\n"
                                     + citations.feedback(bad, list(dict.fromkeys(refs)))})
                    continue
                text = citations.strip(text, bad)
            drafted = any(n == "draft_reply" and isinstance(out, dict) and "error" not in out for n, out in calls)
            if must_draft and not drafted and not draft_nudged and "draft_reply" in tools:
                draft_nudged = True
                record({"step": step, "type": "rejected", "text": text, "latency_ms": model_ms,
                        "reason": "taslak istendi, draft_reply çağrılmadı", "model": reply.model,
                        **_usage(reply)})
                messages.append({"role": "user", "content": f"Önceki cevabın: {text}\n\nGörev müşteriye "
                                 "taslak istiyor ama taslağı kaydetmedin. Metni draft_reply aracıyla kaydet; "
                                 "cevabında sadece kaydettiğini söyle."})
                continue
            record({"step": step, "type": "final", "text": text, "latency_ms": model_ms,
                    "model": reply.model, **_usage(reply)})
            return text, log

        # Modelin isteğini geçmişe ekle, araçları çalıştır, sonuçları da ekle.
        messages.append({"role": "assistant",
                         "tool_calls": [asdict(c) for c in reply.tool_calls],
                         "raw": reply.raw})
        for i, call in enumerate(reply.tool_calls):
            started = time.perf_counter()
            result = execute_tool(call, tools)
            extra = _review_usage(result)
            calls.append((call.name, result))
            messages.append({"role": "tool", "name": call.name, "content": result})
            record({"step": step, "type": "tool", "name": call.name,
                    "args": call.args, "result": result, "model": reply.model,
                    # Modelin karar süresi ve kullanımı o turun ilk aracına yazılır (iki kez sayılmasın).
                    "latency_ms": _ms(started) + (model_ms if i == 0 else 0),
                    **_add_usage(_usage(reply) if i == 0 else {}, extra)})

    record({"step": max_steps, "type": "stopped", "reason": "max_steps", "latency_ms": 0})
    return "Adım limitine ulaşıldı, cevap üretilemedi.", log


def _usage(reply) -> dict:
    return {"input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens,
            "cost_usd": reply.cost_usd}


def _review_usage(result) -> dict:
    """Denetleyicinin kullanımı (app/agent/tools/write.py): sonuçtan çıkarılır, adımın kullanımına eklenir."""
    if isinstance(result, dict) and isinstance(result.get("review"), dict):
        return result["review"].pop("usage", None) or {}
    return {}


def _add_usage(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k in ("input_tokens", "output_tokens", "cost_usd"):
        if extra.get(k) is not None:
            out[k] = (out.get(k) or 0) + extra[k]
    return out


def _ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
