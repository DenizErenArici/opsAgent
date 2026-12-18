"""Senaryolu mock model (case §12.2): görev metnindeki anahtar ifadeye göre adım oynatır.

Panelden ve API'den ajanı ağ/kota olmadan denemek için. Testlerdeki MockModel'den farkı:
senaryo sabit liste değil, görevi okuyup seçiliyor ve araç sonuçlarına bakarak cevap yazıyor.
"""
import os
import re
import time

from app.agent.prompts import COMPANY_PREFIX

from .base import ModelReply, ToolCall

RESUME_MARK = "[ONAY SONUCU]"  # app/services/agent_runs.py devam mesajına koyar

HELP = ("Mock model bu görevi tanımıyor. Denenebilecekler: 'açık talepleri listele', "
        "'iade süresi kaç gün', 'prosedür: iade-talebi-inceleme', "
        "'talep 12 durumunu çözüldü yap', 'müşteri 5 planı ne', 'olmayan_arac', 'sonsuz'.")


class ScenarioModel:
    model = "mock-scenario"

    def __init__(self, latency_ms: int | None = None):
        # Yük testi için yapay "düşünme" süresi (qwen3:8b ~1.8 sn/çağrı). Varsayılan 0.
        self.latency_ms = (int(os.environ.get("MOCK_LATENCY_MS", "0"))
                           if latency_ms is None else latency_ms)

    def generate(self, messages: list[dict], tools: list[dict]) -> ModelReply:
        if self.latency_ms:
            time.sleep(self.latency_ms / 1000)
        task = messages[0]["content"]
        # İlk satır kiracının şirket bilgisi (agent_runs.company_line): görev değil, sorguya karışmasın.
        if task.startswith(COMPANY_PREFIX):
            task = task.split("\n", 1)[1] if "\n" in task else ""
        low = task.lower()
        turn = sum(1 for m in messages if m["role"] == "assistant")
        results = [m["content"] for m in messages if m["role"] == "tool"]
        last = results[-1] if results else {}
        number = re.search(r"\d+", task)

        if RESUME_MARK in task:
            return ModelReply(text="Onay sonucu: " + task.split(RESUME_MARK, 1)[1].strip())
        if "prosedür:" in low:  # "prosedür: iade-talebi-inceleme" → load_skill
            if turn == 0:
                name = low.split("prosedür:", 1)[1].strip()
                return ModelReply(tool_calls=[ToolCall("load_skill", {"name": name})])
            if "error" in last:
                return ModelReply(text=last["error"])
            return ModelReply(text=f"Prosedür yüklendi ({last['name']}). İlk adım: "
                                   + last["procedure"].splitlines()[0])
        if "iade" in low or "dokümanlarda ara" in low:
            if turn == 0:
                query = re.sub(r"(?i)dokümanlarda ara:\s*", "", task)
                return ModelReply(tool_calls=[ToolCall("search_docs", {"query": query})])
            if "error" in last:
                return ModelReply(text="Doküman araması şu an kullanılamıyor; lütfen sonra tekrar deneyin.")
            if not last.get("results"):
                return ModelReply(text="Dokümanlarda bulamadım.")
            top = last["results"][0]
            return ModelReply(text=f"{top['content'][:300]} [Kaynak: {top['ref']}]")
        if "sonsuz" in low:
            return ModelReply(tool_calls=[ToolCall("list_plans", {})])
        if "olmayan_arac" in low:
            if turn == 0:
                return ModelReply(tool_calls=[ToolCall("delete_everything", {})])
            return ModelReply(text=f"Bu işlemi yapamıyorum: {last.get('error')}")
        if "çözüldü yap" in low and number:
            tid = int(number.group())
            if turn == 0:
                return ModelReply(tool_calls=[ToolCall("get_ticket", {"ticket_id": tid})])
            if turn == 1 and "error" not in last:
                return ModelReply(tool_calls=[ToolCall("update_ticket_status", {
                    "ticket_id": tid, "status": "RESOLVED",
                    "reason": "Kullanıcı talebin çözüldü olarak işaretlenmesini istedi."})])
            if "error" in last:
                return ModelReply(text=f"Yapılamadı: {last['error']}")
            return ModelReply(text=f"Talep #{tid} için 'çözüldü' önerisi onay bekliyor.")
        if "açık talep" in low:
            if turn == 0:
                return ModelReply(tool_calls=[ToolCall("search_tickets", {"status": "OPEN"})])
            ids = ", ".join(f"#{t['id']}" for t in last.get("tickets", []))
            return ModelReply(text=f"{last.get('count', 0)} açık talep bulundu: {ids}")
        if "plan" in low and "müşteri" in low and number:
            if turn == 0:
                return ModelReply(tool_calls=[ToolCall("get_customer_plan",
                                                       {"customer_id": int(number.group())})])
            if "error" in last:
                return ModelReply(text=last["error"])
            return ModelReply(text=f"{last['company_name']}: {last['plan']['name']} planı.")
        return ModelReply(text=HELP)
