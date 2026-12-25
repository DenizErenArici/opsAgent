"""Örnek kiracı sunucusu: OpsAgent webhook'larını alır, imzayı doğrular, son 50 olayı gösterir.

Kiracının kendi sisteminde yazacağı kodun en küçük hâli; repo dışına kopyalanabilsin diye OpsAgent'tan
hiçbir şey import etmez (doğrulama kendi kopyası, tests/test_tenant_server.py servistekiyle aynı mı bakar).

    set TENANT_WEBHOOK_SECRET=whsec_...   (panelde uç oluşturulunca bir kez gösterilen sır)
    python -m uvicorn examples.tenant_server.app:app --port 8020

TENANT_FAIL_RATE=0.2: isteklerin %20'sine 500 döner (yeniden deneme yük testi için).
"""
import base64
import hashlib
import hmac
import html
import json
import os
import random
import time
from collections import deque

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

app = FastAPI(title="Örnek kiracı sunucusu")
EVENTS: deque = deque(maxlen=50)
SEEN: deque = deque(maxlen=10_000)  # tekrar ayıklama: aynı webhook-id ikinci kez işlenmez


def verify(secret: str, headers, body: bytes, *, now: int, tolerance: int = 300) -> bool:
    """Standard Webhooks doğrulaması: v1 = base64(HMAC-SHA256(sır, f'{id}.{ts}.{gövde}'))."""
    try:
        msg_id, ts = headers["webhook-id"], int(headers["webhook-timestamp"])
    except (KeyError, ValueError):
        return False
    if abs(now - ts) > tolerance:  # eski istek tekrar oynatılmasın
        return False
    key = base64.b64decode(secret.removeprefix("whsec_"))
    mac = hmac.new(key, f"{msg_id}.{ts}.".encode() + body, hashlib.sha256).digest()
    expected = "v1," + base64.b64encode(mac).decode()
    return any(hmac.compare_digest(expected, s) for s in headers.get("webhook-signature", "").split())


@app.post("/hook")
async def hook(request: Request):
    body = await request.body()
    if not verify(os.environ.get("TENANT_WEBHOOK_SECRET", ""), request.headers, body, now=int(time.time())):
        return JSONResponse({"error": "imza geçersiz"}, status_code=401)
    if random.random() < float(os.environ.get("TENANT_FAIL_RATE", "0") or 0):
        return JSONResponse({"error": "deneme hatası"}, status_code=500)
    msg_id = request.headers["webhook-id"]
    if msg_id not in SEEN:  # yeniden deneme aynı id ile gelir: bir kez işle, yine 200 dön
        SEEN.append(msg_id)
        EVENTS.appendleft({"id": msg_id, "received": time.strftime("%H:%M:%S"), "event": json.loads(body)})
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
def index():
    rows = "".join(
        f"<tr><td>{html.escape(e['received'])}</td><td>{html.escape(str(e['event'].get('type')))}</td>"
        f"<td><pre>{html.escape(json.dumps(e['event'].get('data'), ensure_ascii=False, indent=1))}</pre></td></tr>"
        for e in EVENTS)
    return (f"<!doctype html><meta charset=utf-8><title>Kiracı sunucusu</title><h1>Son olaylar ({len(EVENTS)})</h1>"
            f"<table border=1 cellpadding=4><tr><th>Saat</th><th>Olay</th><th>Veri</th></tr>{rows}</table>")
