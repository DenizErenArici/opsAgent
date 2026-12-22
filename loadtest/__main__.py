"""python -m loadtest --users 50 --duration 120 --label before

Sunucu (uvicorn) ve worker ayrı terminallerde açık olmalı; model senaryolu mock
(AGENT_MODEL=mock, MOCK_LATENCY_MS=1500 önerilir). Rapor eval/reports/'a JSON yazılır.
"""
import argparse
import asyncio
import json
import os
import random
import time
from datetime import datetime
from pathlib import Path

import httpx
from sqlalchemy import func, select

from .stats import Recorder
from .users import USER_TYPES

REPORTS = Path(__file__).resolve().parent.parent / "eval" / "reports"


def assign(users: int, mix: tuple[int, int, int]) -> list[str]:
    """Ağırlığa göre kullanıcı türleri (rep, agent, editor); ağırlığı 0 olmayan tür en az 1."""
    names = list(USER_TYPES)
    counts = [max(1, round(users * w / sum(mix))) if w else 0 for w in mix]
    counts[0] += users - sum(counts)  # yuvarlama artığı temsilciye
    return [n for n, c in zip(names, counts) for _ in range(max(c, 0))]


def keys_for_users(keys: list[str], users: int) -> list[str | None]:
    """Kullanıcı i -> anahtar i mod n (her anahtar bir kiracı: trafik kiracılara dağılır)."""
    return [keys[i % len(keys)] if keys else None for i in range(users)]


async def run(base_url: str, users: int, duration_s: float, ramp_s: float,
              mix: tuple[int, int, int], seed: int = 1,
              transport: httpx.AsyncBaseTransport | None = None,
              api_keys: list[str] | None = None) -> tuple[Recorder, float]:
    rec = Recorder()
    kinds = assign(users, mix)
    limits = httpx.Limits(max_connections=users, max_keepalive_connections=users)
    user_keys = keys_for_users(api_keys or [], len(kinds))
    clients = {k: httpx.AsyncClient(base_url=base_url, timeout=30, limits=limits, transport=transport,
                                    headers={"Authorization": f"Bearer {k}"} if k else None)
               for k in dict.fromkeys(user_keys)}
    started = time.monotonic()
    deadline = started + duration_s
    try:
        async def one(i: int, kind: str):
            await asyncio.sleep(ramp_s * i / max(1, len(kinds)))  # kullanıcılar kademeli gelir
            await USER_TYPES[kind](clients[user_keys[i]], rec, random.Random(seed + i), deadline)

        await asyncio.gather(*(one(i, k) for i, k in enumerate(kinds)))
    finally:
        for c in clients.values():
            await c.aclose()
    return rec, time.monotonic() - started


def print_table(summary: dict, queue: dict | None) -> None:
    print(f"\n{'uç':38} {'adet':>6} {'hata%':>6} {'p50':>8} {'p95':>8} {'p99':>8} {'rps':>6}")
    for name, m in summary.items():
        print(f"{name:38} {m['count']:6} {m['error_rate'] * 100:6.1f} {m['p50']:8.0f} "
              f"{m['p95']:8.0f} {m['p99']:8.0f} {m['rps']:6.1f}")
    if queue:
        print("\nkuyruk:", ", ".join(f"{k}={v}" for k, v in queue.items()))


def main() -> None:
    p = argparse.ArgumentParser(description="Defterix yük testi")
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    p.add_argument("--users", type=int, default=50)
    p.add_argument("--duration", type=float, default=120)
    p.add_argument("--ramp", type=float, default=10)
    p.add_argument("--mix", default="70,20,10", help="temsilci,ajan,editör ağırlıkları")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--label", default="run")
    p.add_argument("--no-db", action="store_true", help="kuyruk metriklerini atla")
    p.add_argument("--tenant", default="defterix", help="run metriklerinin kiracısı (anahtarın kiracısı)")
    p.add_argument("--api-key", default=os.environ.get("OPSAGENT_API_KEY"),
                   help="API anahtarı ya da virgüllü liste (kiracı başına bir anahtar; env OPSAGENT_API_KEY). Ajan kullanıcısı için rol AGENT+ onay için "
                        "APPROVER+; sunucuda AGENT_RUNS_PER_HOUR yük testine göre yükseltilmeli (varsayılan 60)")
    a = p.parse_args()
    if not a.api_key:
        p.error("API anahtarı yok: python -m app.admin api-key create --tenant defterix --name loadtest "
                "--role APPROVER ile üret, --api-key ya da OPSAGENT_API_KEY ile ver")
    mix = tuple(int(x) for x in a.mix.split(","))

    since = None
    if not a.no_db:
        from app.core.db import SessionLocal
        with SessionLocal() as s:  # sadece DB saati: kiracı gerekmez
            since = s.scalar(select(func.now()))  # DB saati: süreçler arası saat farkı olmasın

    print(f"{a.users} kullanıcı ({dict(zip(USER_TYPES, mix))}), {a.duration:.0f} sn, hedef {a.base_url}")
    rec, took = asyncio.run(run(a.base_url, a.users, a.duration, a.ramp, mix, a.seed,
                                 api_keys=[k.strip() for k in a.api_key.split(",") if k.strip()]))
    summary = rec.summary(took)

    queue = None
    if since is not None:
        from app.core.db import tenant_session_by_slug

        from .dbmetrics import queue_metrics
        with tenant_session_by_slug(a.tenant) as s:  # agent_runs RLS'li: kiracısız 0 satır görünür
            queue = queue_metrics(s, since)

    print_table(summary, queue)
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"load-{datetime.now():%Y%m%d-%H%M}-{a.label}.json"
    out.write_text(json.dumps({"meta": {"label": a.label, "users": a.users, "duration_s": round(took, 1),
                                        "mix": mix, "base_url": a.base_url,
                                        "note": "üreteç ve sunucu aynı makinede",
                                        "keys": len(a.api_key.split(","))},
                               "endpoints": summary, "queue": queue},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nrapor: {out}")


if __name__ == "__main__":
    main()
