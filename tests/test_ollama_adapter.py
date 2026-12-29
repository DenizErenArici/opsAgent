"""Ollama ajan adaptörü. Ağ yok: httpx MockTransport sahte Ollama cevabı verir."""
import json

import httpx

from app.agent.adapters.base import ToolCall
from app.agent.adapters.ollama import OllamaModel
from app.agent.prompts import DEFAULT_SYSTEM

TOOLS = [{"name": "get_ticket", "description": "Talebi getirir.",
          "parameters": {"type": "object", "properties": {"ticket_id": {"type": "integer"}}}}]


def _model(reply: dict, seen: list) -> OllamaModel:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"message": reply})
    return OllamaModel(url="http://ollama", model="qwen3:8b",
                       client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_request_format():
    seen = []
    _model({"role": "assistant", "content": "tamam"}, seen).generate(
        [{"role": "user", "content": "Talep 5 ne durumda?"}], TOOLS)
    body = seen[0]
    assert body["model"] == "qwen3:8b" and body["stream"] is False
    assert body["think"] is False  # Qwen3'ün uzun düşünme metni kapalı (hız)
    assert body["keep_alive"]  # model GPU'da kalsın, her görevde yeniden yüklenmesin
    assert body["messages"][0] == {"role": "system", "content": DEFAULT_SYSTEM}
    assert body["tools"][0] == {"type": "function", "function": TOOLS[0]}


def test_tool_call_is_parsed():
    seen = []
    reply = _model({"role": "assistant", "content": "", "tool_calls": [
        {"function": {"name": "get_ticket", "arguments": {"ticket_id": 5}}}]}, seen
    ).generate([{"role": "user", "content": "x"}], TOOLS)
    assert reply.tool_calls == [ToolCall("get_ticket", {"ticket_id": 5})] and reply.text is None


def test_history_is_converted():
    # Önceki tur: modelin araç çağrısı + aracın sonucu (dict) Ollama biçimine çevrilir.
    seen = []
    _model({"role": "assistant", "content": "bitti"}, seen).generate([
        {"role": "user", "content": "x"},
        {"role": "assistant", "tool_calls": [{"name": "get_ticket", "args": {"ticket_id": 5}}],
         "raw": None},
        {"role": "tool", "name": "get_ticket", "content": {"id": 5, "status": "OPEN", "not": "ç"}},
    ], TOOLS)
    msgs = seen[0]["messages"]
    assert msgs[2] == {"role": "assistant", "content": "", "tool_calls": [
        {"function": {"name": "get_ticket", "arguments": {"ticket_id": 5}}}]}
    assert msgs[3]["role"] == "tool" and msgs[3]["tool_name"] == "get_ticket"
    assert json.loads(msgs[3]["content"]) == {"id": 5, "status": "OPEN", "not": "ç"}


def test_ollama_strips_thinking():
    # think=false'a rağmen cevapta düşünme bloğu gelirse cevaba ve kayda karışmasın.
    reply = _model({"role": "assistant", "content": "<think>\nhmm\n</think>\n\nTalep açık."}, []
                   ).generate([{"role": "user", "content": "x"}], TOOLS)
    assert reply.text == "Talep açık."


def test_get_model_selects_ollama(monkeypatch):
    from app.agent.models import get_model
    monkeypatch.setenv("AGENT_MODEL", "ollama")
    assert isinstance(get_model(), OllamaModel)


def test_num_gpu_is_sent_only_when_set(monkeypatch):
    """OLLAMA_NUM_GPU: dizüstü GPU'da yük azaltma (config.ollama_options); boşsa Ollama karar verir."""
    seen = []
    from app.core import config
    monkeypatch.setattr(config, "OLLAMA_NUM_GPU", None)
    _model({"role": "assistant", "content": "x"}, seen).generate([{"role": "user", "content": "x"}], TOOLS)
    monkeypatch.setattr(config, "OLLAMA_NUM_GPU", 20)
    _model({"role": "assistant", "content": "x"}, seen).generate([{"role": "user", "content": "x"}], TOOLS)
    assert "num_gpu" not in seen[0]["options"] and seen[1]["options"]["num_gpu"] == 20


def test_tool_call_written_as_text_is_recovered():
    # qwen3:8b ara sıra çağrıyı <tool_call> etiketi olmadan metne yazıyor; Ollama çözemeyip content
    # olarak döndürüyor (29 Aralık ana set: 150 koşuda 5). Metnin tamamı ad + JSON ise çağrıdır.
    reply = _model({"role": "assistant", "content": 'get_ticket\n{"ticket_id": 5}'}, []).generate(
        [{"role": "user", "content": "x"}], TOOLS)
    assert reply.tool_calls == [ToolCall("get_ticket", {"ticket_id": 5})] and reply.text is None


def test_text_that_only_mentions_a_tool_stays_text():
    for content in ('get_ticket ile baktım: {"ticket_id": 5} açık.',  # metnin tamamı değil
                    'search_docs\n{"query": "iade"}',                 # bu turda verilmeyen araç
                    'get_ticket\n{"ticket_id": 5',                     # bozuk JSON
                    'get_ticket\n[5]'):                                # nesne değil
        reply = _model({"role": "assistant", "content": content}, []).generate(
            [{"role": "user", "content": "x"}], TOOLS)
        assert reply.tool_calls == [] and reply.text == content, content
