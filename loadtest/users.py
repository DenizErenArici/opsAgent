"""Sanal kullanıcılar. Her biri süre dolana kadar döner; hiçbir hata dışarı sızmaz, sayılır.

Uç adları yol şablonu ("GET /tickets/{id}"): rapor id başına değil, uç başına toplanır.
"""
import asyncio
import random
import time

import httpx

from .stats import Recorder

API = "/api/v1"
AGENT_TIMEOUT_S = 120  # worker yoksa ya da çok gerideyse ajan kullanıcısı sonsuza beklemesin
POLL_S = 1.0
STATUSES = [None, "OPEN", "IN_PROGRESS", "WAITING", "RESOLVED"]
WORDS = ["fatura", "ödeme", "e-fatura", "iade", "limit", "banka", "şifre", "entegrasyon"]


async def timed(rec: Recorder, name: str, client: httpx.AsyncClient, method: str, url: str,
                **kw) -> dict | None:
    """İsteği atar, süresini kaydeder; başarılıysa zarfın data'sını, değilse None döner."""
    started = time.perf_counter()
    try:
        r = await client.request(method, url, **kw)
        ok = r.status_code < 400 and r.json().get("success", False)
        data = r.json()["data"] if ok else None
    except (httpx.HTTPError, ValueError):  # bağlantı/zaman aşımı/bozuk JSON
        ok, data = False, None
    rec.add(name, (time.perf_counter() - started) * 1000, ok)
    return data


async def think(rng: random.Random) -> None:
    await asyncio.sleep(rng.uniform(0.5, 2.0))  # insan iki tık arasında bekler


async def rep_user(client, rec, rng, deadline: float) -> None:
    """Temsilci: listeler, filtreler, arar, talep açar, müşteriye bakar; arada not/öncelik."""
    while time.monotonic() < deadline:
        params = {"limit": 50, "offset": rng.choice([0, 0, 0, 50, 100, 500, 2000])}
        if status := rng.choice(STATUSES):
            params["status"] = status
        if rng.random() < 0.3:
            params["q"] = rng.choice(WORDS)
        tickets = await timed(rec, "GET /tickets", client, "GET", f"{API}/tickets", params=params)
        await think(rng)
        if not tickets:
            continue
        t = rng.choice(tickets)
        detail = await timed(rec, "GET /tickets/{id}", client, "GET", f"{API}/tickets/{t['id']}")
        if detail and rng.random() < 0.5:
            await timed(rec, "GET /customers/{id}", client, "GET",
                        f"{API}/customers/{detail['customer_id']}")
        roll = rng.random()
        if roll < 0.10:
            await timed(rec, "POST /tickets/{id}/messages", client, "POST",
                        f"{API}/tickets/{t['id']}/messages",
                        json={"kind": "INTERNAL_NOTE", "author": "loadtest", "body": "yük testi notu"})
        elif roll < 0.15:
            await timed(rec, "PATCH /tickets/{id}", client, "PATCH", f"{API}/tickets/{t['id']}",
                        json={"priority": rng.choice(["LOW", "MEDIUM", "HIGH"])})
        await think(rng)


async def agent_user(client, rec, rng, deadline: float) -> None:
    """Ajan kullanıcısı: görev verir, bitmesini bekler, öneri varsa onaylar, devamı bekler."""
    while time.monotonic() < deadline:
        open_ = await timed(rec, "GET /tickets", client, "GET", f"{API}/tickets",
                            params={"status": "OPEN", "limit": 50, "offset": rng.randint(0, 20) * 50})
        tid = rng.choice(open_)["id"] if open_ else 1
        cid = rng.choice(open_)["customer_id"] if open_ else 1
        question = rng.choice(["açık talepleri listele", "iade süresi kaç gün",
                               f"müşteri {cid} planı ne", f"talep {tid} durumunu çözüldü yap"])
        started = time.perf_counter()
        run = await timed(rec, "POST /agent/runs", client, "POST", f"{API}/agent/runs",
                          json={"question": question})
        final = await _wait(client, rec, run, rng) if run else None
        rec.add("agent end-to-end", (time.perf_counter() - started) * 1000,
                bool(final) and final["status"] == "DONE")
        await think(rng)


async def _wait(client, rec, run: dict, rng) -> dict | None:
    """Run bitene kadar yoklar; onay bekliyorsa onaylar. Zaman aşımında None."""
    limit = time.monotonic() + AGENT_TIMEOUT_S
    while time.monotonic() < limit:
        await asyncio.sleep(POLL_S)
        run = await timed(rec, "GET /agent/runs/{id}", client, "GET", f"{API}/agent/runs/{run['id']}") or run
        if run["status"] == "WAITING_APPROVAL":
            for a in run["pending_actions"]:
                if a["status"] == "PENDING":
                    await timed(rec, "POST /pending-actions/{id}/approve", client, "POST",
                                f"{API}/agent/pending-actions/{a['id']}/approve",
                                json={"decided_by": "loadtest"})
        elif run["status"] in ("DONE", "FAILED"):
            return run
    return None


async def editor_user(client, rec, rng, deadline: float) -> None:
    """Editör: makale listesi, bir makaleyi günceller (indeksleme işi kuyruğa düşer)."""
    while time.monotonic() < deadline:
        articles = await timed(rec, "GET /articles", client, "GET", f"{API}/articles")
        await think(rng)
        if articles:
            a = rng.choice(articles)
            body = a["body"].split("\n\n[güncellendi]")[0] + f"\n\n[güncellendi] {rng.randint(1, 10**6)}"
            await timed(rec, "PUT /articles/{id}", client, "PUT", f"{API}/articles/{a['id']}",
                        json={k: a[k] for k in ("slug", "title", "kind", "status")} | {"body": body})
        await think(rng)


USER_TYPES = {"rep": rep_user, "agent": agent_user, "editor": editor_user}
