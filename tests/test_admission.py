"""Kabul kapısı (1c yük testi bulgusu): içeri giren istek sayısı ≤ bağlantı havuzu ve iş parçacığı havuzu.

İçerideki her istek bir bağlantı ve bir iş parçacığı bulabilir; kapıda bekleyen hiçbirini tutmaz.
Böylece "bağlantı tutan iş parçacığı bekler, iş parçacığı tutan bağlantı bekler" kilitlenmesi oluşamaz.
"""
import anyio
import anyio.to_thread

from app.core.admission import MAX_IN_FLIGHT, AdmissionGate
from app.core.db import engine
from app.main import app


def test_gate_admits_at_most_limit():
    inside = peak = 0

    async def slow_app(scope, receive, send):
        nonlocal inside, peak
        inside += 1
        peak = max(peak, inside)
        await anyio.sleep(0.02)
        inside -= 1

    gate = AdmissionGate(slow_app, limit=2)

    async def main():
        async with anyio.create_task_group() as tg:
            for _ in range(6):
                tg.start_soon(gate, {"type": "http"}, None, None)

    anyio.run(main)
    assert peak == 2


async def _thread_tokens() -> float:
    return anyio.to_thread.current_default_thread_limiter().total_tokens


def test_app_gate_fits_pools():
    assert any(m.cls is AdmissionGate for m in app.user_middleware)
    assert MAX_IN_FLIGHT <= engine.pool.size() + engine.pool._max_overflow
    assert MAX_IN_FLIGHT <= anyio.run(_thread_tokens)
