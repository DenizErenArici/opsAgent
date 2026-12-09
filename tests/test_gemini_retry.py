"""Gemini yeniden deneme ayarı gerçek SDK ile çalışıyor mu? Ağ yok: yerel sahte sunucu
iki kez 429 (kota) döner, üçüncüde cevap verir. Bekleme süreleri test için kısaltılır."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.agent.adapters.gemini import HTTP_OPTIONS, GeminiModel


def _fake_gemini(fail_times: int):
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            self.rfile.read(int(self.headers["Content-Length"]))
            calls.append(self.path)
            if len(calls) <= fail_times:
                body, code = {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}}, 429
            else:
                body, code = {"candidates": [{"content": {"role": "model", "parts": [{"text": "tamam"}]}}]}, 200
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, calls


def _model(server, monkeypatch) -> GeminiModel:
    from google import genai

    monkeypatch.setenv("GEMINI_API_KEY", "test")
    m = GeminiModel(model="gemini-test")
    fast = HTTP_OPTIONS.retry_options.model_copy(update={"initial_delay": 0.01, "max_delay": 0.05})
    opts = HTTP_OPTIONS.model_copy(update={"base_url": f"http://127.0.0.1:{server.server_port}",
                                           "retry_options": fast})
    m.client = genai.Client(api_key="test", http_options=opts)
    return m


def test_retries_429_then_succeeds(monkeypatch):
    server, calls = _fake_gemini(fail_times=2)
    try:
        reply = _model(server, monkeypatch).generate([{"role": "user", "content": "x"}], [])
    finally:
        server.shutdown()
    assert reply.text == "tamam" and len(calls) == 3


def test_gives_up_after_attempts(monkeypatch):
    server, calls = _fake_gemini(fail_times=10)
    try:
        with pytest.raises(Exception):
            _model(server, monkeypatch).generate([{"role": "user", "content": "x"}], [])
    finally:
        server.shutdown()
    assert len(calls) == HTTP_OPTIONS.retry_options.attempts
