"""Webhook: onaylanan işlem/cevap kiracının sistemine imzalı ve yeniden denemeli gider (Aşama 5a).

İmza Standard Webhooks şartnamesi (standardwebhooks.com): başlıklar webhook-id, webhook-timestamp,
webhook-signature = "v1,<base64(HMAC-SHA256(sır, f'{id}.{ts}.{gövde}'))>". Kiracı hazır kütüphanelerle doğrular.
Sır DB'de durmaz: SECRET_KEY + kiracı + uç + sürümden türetilir (secret_for); çevirmek = sürümü artırmak.
"""
import base64
import hashlib
import hmac
import json
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from app.core import config
from app.core.egress import UnsafeUrl, Unresolved, check_url, safe_request
from app.core.errors import AppError, ConflictError, InvalidTransitionError, NotFoundError
from app.models.enums import DeliveryStatus
from app.models.tables import WebhookDelivery, WebhookEndpoint
from app.services import audit, jobs, outbox


def _key(secret: str) -> bytes:
    return base64.b64decode(secret.removeprefix("whsec_"))


def sign(secret: str, msg_id: str, timestamp: int, body: bytes) -> str:
    mac = hmac.new(_key(secret), f"{msg_id}.{timestamp}.".encode() + body, hashlib.sha256).digest()
    return "v1," + base64.b64encode(mac).decode()


def secret_for(tenant_id: int, endpoint_id: int, version: int) -> str:
    if not config.SECRET_KEY:
        raise RuntimeError("SECRET_KEY yok: .env'e ekle.")
    raw = hmac.new(config.SECRET_KEY.encode(), f"webhook:{tenant_id}:{endpoint_id}:{version}".encode(),
                   hashlib.sha256).digest()
    return "whsec_" + base64.b64encode(raw).decode()


def verify(secret: str, headers: dict, body: bytes, *, now: int, tolerance: int = 300) -> bool:
    try:
        msg_id, ts = headers["webhook-id"], int(headers["webhook-timestamp"])
    except (KeyError, ValueError):
        return False
    if abs(now - ts) > tolerance:
        return False
    expected = sign(secret, msg_id, ts, body)
    return any(hmac.compare_digest(expected, s) for s in headers.get("webhook-signature", "").split())


# ---------- Giden kutusu ----------

EVENTS = ("action.executed", "reply.approved", "webhook.test")
RETRY = [60, 300, 1800, 7200, 21600]  # sn; 1. hatadan sonra 1 dk ... 5. hatadan sonra 6 sa; 6. hata = FAILED
MAX_ATTEMPTS = len(RETRY) + 1
TIMEOUT = 10
ERROR_MAX = 500


def emit(s: Session, event: str, data: dict, subscribed: str | None = None) -> list[WebhookDelivery]:
    """Olayı etkin ve abone her uç için giden kutusuna yazar + kuyruğa iş koyar. Çağıranın transaction'ında:
    onay geri alınırsa teslimat da gider; commit çağıranın.
    subscribed: bu olaya abone uçlara gider (ör. geri alma, işlemi duyan uca)."""
    payload = {"type": event, "timestamp": datetime.now(timezone.utc).isoformat(), "data": data}
    out = []
    for ep in s.scalars(select(WebhookEndpoint).where(WebhookEndpoint.active.is_(True)).order_by(WebhookEndpoint.id)):
        if (subscribed or event) not in ep.events:
            continue
        d = WebhookDelivery(endpoint_id=ep.id, event=event, payload=payload, status=DeliveryStatus.PENDING, attempts=0)
        s.add(d)
        s.flush()
        jobs.enqueue(s, "webhook", {"delivery_id": str(d.id)})
        out.append(d)
    return out


def _fail(d: WebhookDelivery, error: str) -> None:
    d.status, d.next_attempt_at, d.last_error = DeliveryStatus.FAILED, None, error[:ERROR_MAX]


def _post(url: str, *, follow_redirects: bool = False, **kw) -> httpx.Response:
    """Gerçek gönderim: IP sabitlemeli (egress.safe_request), yönlendirme izlenmez, cevabın gövdesi okunmaz."""
    r = safe_request("POST", url, max_redirects=0, **kw)
    r.close()
    return r


def deliver(s: Session, payload: dict, *, post=_post, now: datetime | None = None) -> None:
    """Worker işleyicisi: bir deneme. Hata fırlatmaz; sonraki denemeyi kendisi kuyruğa koyar
    (jobs'un genel 5 sn'lik yeniden denemesi webhook takvimine uymaz)."""
    now = now or datetime.now(timezone.utc)
    d = s.get(WebhookDelivery, uuid.UUID(payload["delivery_id"]), with_for_update=True)
    if d is None or d.status != DeliveryStatus.PENDING:  # silinmiş uç ya da aynı iş iki kez alındı
        return
    ep = d.endpoint
    if not ep.active:
        _fail(d, "Uç pasif.")
        return
    try:
        check_url(ep.url)  # kayıttan sonra DNS iç ağa dönmüş olabilir
    except Unresolved:
        pass  # geçici olabilir: gönderim yeniden çözer, hata orada takvimle yeniden denenir
    except UnsafeUrl as e:
        _fail(d, str(e))
        return
    body = json.dumps(d.payload, separators=(",", ":"), ensure_ascii=False).encode()
    ts = int(now.timestamp())
    headers = {"webhook-id": str(d.id), "webhook-timestamp": str(ts),
               "webhook-signature": sign(secret_for(ep.tenant_id, ep.id, ep.secret_version), str(d.id), ts, body),
               "content-type": "application/json", "user-agent": "OpsAgent-Webhooks/1"}
    d.attempts += 1
    if outbox.is_demo(s):  # demo: imzalı istek ağa çıkmaz, Giden kutusunda görünür
        outbox.record(s, "WEBHOOK", ep.url, d.event,
                      "".join(f"{k}: {v}\n" for k, v in headers.items()) + "\n" + body.decode())
        d.status, d.delivered_at, d.next_attempt_at, d.last_error = DeliveryStatus.DELIVERED, now, None, None
        s.flush()
        return
    try:
        r = post(ep.url, content=body, headers=headers, timeout=TIMEOUT, follow_redirects=False)
        d.last_status_code, error = r.status_code, (None if 200 <= r.status_code < 300 else f"HTTP {r.status_code}")
    except Unresolved as e:  # DNS takıldı: ağ hatası gibi
        d.last_status_code, error = None, str(e)
    except UnsafeUrl as e:  # DNS bu arada iç ağa döndü: tekrar denemek anlamsız
        _fail(d, str(e))
        s.flush()
        return
    except httpx.HTTPError as e:
        d.last_status_code, error = None, f"{type(e).__name__}: {e}"
    if error is None:
        d.status, d.delivered_at, d.next_attempt_at, d.last_error = DeliveryStatus.DELIVERED, now, None, None
    elif d.last_status_code == 410:  # alıcı "bu adres artık yok" diyor: denemeyi bırak, ucu kapat
        _fail(d, "HTTP 410: alıcı adresi kapattı; uç pasifleştirildi.")
        before = _state(ep)
        ep.active = False
        audit.record(s, audit.WEBHOOK_UPDATED, "webhook", ep.id, before, _state(ep))  # sahibin ziline düşer
    elif d.attempts >= MAX_ATTEMPTS:
        _fail(d, error)
    else:
        d.last_error, d.next_attempt_at = error[:ERROR_MAX], now + timedelta(seconds=RETRY[d.attempts - 1])
        jobs.enqueue(s, "webhook", payload, run_after=d.next_attempt_at)
    s.flush()


# ---------- Uç yönetimi (API, OWNER) ----------

MAX_ENDPOINTS = 5


def _endpoint(s: Session, endpoint_id: int) -> WebhookEndpoint:
    ep = s.get(WebhookEndpoint, endpoint_id)  # RLS: başka kiracının ucu "yok" görünür
    if ep is None:
        raise NotFoundError("Webhook ucu bulunamadı")
    return ep


def _safe(url: str) -> str:
    try:
        check_url(url)
    except UnsafeUrl as e:
        raise AppError(str(e)) from None
    return url


def _state(ep: WebhookEndpoint) -> dict:
    return {"url": ep.url, "events": list(ep.events), "active": ep.active, "secret_version": ep.secret_version}


def create_endpoint(s: Session, url: str, events: list[str]) -> tuple[WebhookEndpoint, str]:
    """Sır sadece burada (ve rotate'te) döner; DB'de ve denetim kaydında yok."""
    if s.scalar(select(func.count()).select_from(WebhookEndpoint)) >= MAX_ENDPOINTS:
        raise ConflictError(f"En fazla {MAX_ENDPOINTS} webhook ucu tanımlanabilir")
    ep = WebhookEndpoint(url=_safe(url), events=list(dict.fromkeys(events)), active=True, secret_version=1)
    s.add(ep)
    s.flush()
    audit.record(s, audit.WEBHOOK_CREATED, "webhook", ep.id, None, _state(ep))
    return ep, secret_for(ep.tenant_id, ep.id, ep.secret_version)


def update_endpoint(s: Session, endpoint_id: int, *, url: str | None = None, events: list[str] | None = None,
                    active: bool | None = None) -> WebhookEndpoint:
    ep = _endpoint(s, endpoint_id)
    before = _state(ep)
    if url is not None:
        ep.url = _safe(url)
    if events is not None:
        ep.events = list(dict.fromkeys(events))
    if active is not None:
        ep.active = active
    s.flush()
    audit.record(s, audit.WEBHOOK_UPDATED, "webhook", ep.id, before, _state(ep))
    return ep


def delete_endpoint(s: Session, endpoint_id: int) -> None:
    ep = _endpoint(s, endpoint_id)
    audit.record(s, audit.WEBHOOK_DELETED, "webhook", ep.id, _state(ep), None)
    s.delete(ep)  # teslimatlar FK ON DELETE CASCADE ile gider
    s.flush()


def rotate(s: Session, endpoint_id: int) -> str:
    """Eski sır hemen geçersiz (sürüm artar). shortcut: iki sırrın birlikte geçerli olduğu geçiş dönemi yok;
    kiracı önce yeni sırrı kurmalı. Gerekirse eski sürümle de imzalanıp başlığa iki imza konur."""
    ep = _endpoint(s, endpoint_id)
    before = _state(ep)
    ep.secret_version += 1
    s.flush()
    audit.record(s, audit.WEBHOOK_UPDATED, "webhook", ep.id, before, _state(ep))
    return secret_for(ep.tenant_id, ep.id, ep.secret_version)


def send_test(s: Session, endpoint_id: int) -> WebhookDelivery:
    """Abonelik ve etkinlikten bağımsız: kiracı adresini sınıyor."""
    ep = _endpoint(s, endpoint_id)
    payload = {"type": "webhook.test", "timestamp": datetime.now(timezone.utc).isoformat(),
               "data": {"endpoint_id": ep.id, "message": "OpsAgent test olayı"}}
    d = WebhookDelivery(endpoint_id=ep.id, event="webhook.test", payload=payload, status=DeliveryStatus.PENDING,
                        attempts=0)
    s.add(d)
    s.flush()
    jobs.enqueue(s, "webhook", {"delivery_id": str(d.id)})
    return d


def list_deliveries(s: Session, endpoint_id: int, before: uuid.UUID | None = None,
                    limit: int = 50) -> list[WebhookDelivery]:
    """Yeniden eskiye; cursor = son görülen teslimat id'si. Aynı transaction'daki teslimatlar aynı created_at'i
    taşır (now()), bu yüzden sıralama (created_at, id)."""
    _endpoint(s, endpoint_id)
    q = (select(WebhookDelivery).where(WebhookDelivery.endpoint_id == endpoint_id)
         .order_by(WebhookDelivery.created_at.desc(), WebhookDelivery.id.desc()).limit(limit))
    if before is not None:
        cur = s.get(WebhookDelivery, before)
        if cur is None:
            raise NotFoundError("Teslimat bulunamadı")
        q = q.where(tuple_(WebhookDelivery.created_at, WebhookDelivery.id) < (cur.created_at, cur.id))
    return list(s.scalars(q))


def resend(s: Session, delivery_id: uuid.UUID) -> WebhookDelivery:
    """Sadece FAILED: aynı webhook-id ile baştan (alıcı tekrar ayıklayabilsin)."""
    d = s.get(WebhookDelivery, delivery_id, with_for_update=True)
    if d is None:
        raise NotFoundError("Teslimat bulunamadı")
    if d.status != DeliveryStatus.FAILED:
        raise InvalidTransitionError("Sadece başarısız teslimat yeniden gönderilir")
    d.status, d.attempts, d.next_attempt_at, d.last_error = DeliveryStatus.PENDING, 0, None, None
    s.flush()
    jobs.enqueue(s, "webhook", {"delivery_id": str(d.id)})
    return d
