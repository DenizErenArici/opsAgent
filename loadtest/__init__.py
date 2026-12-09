"""Yük testi (Faz B): kendi trafik üretecimiz (asyncio + httpx, yeni bağımlılık yok).

    python -m loadtest --users 50 --duration 120 --label before
    python -m loadtest.compare eval/reports/load-...-before.json eval/reports/load-...-after.json
    python -m loadtest.explain --label before
"""
