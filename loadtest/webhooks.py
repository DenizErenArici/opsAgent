"""Webhook ve CSV ölçümü (Aşama 5a).

    python -m loadtest.webhooks --events 2000 --fail-rate 0.2     # yük: örnek sunucu + kendi worker'ı
    python -m loadtest.webhooks --explain                          # 100k teslimatta liste sorgusu planı (geri alınır)
    python -m loadtest.webhooks --csv                              # 10.000 müşteri içe aktarma süresi (geri alınır)

Yük modu örnek kiracı sunucusunu (examples/tenant_server) ve 4 yuvalı bir worker'ı kendisi başlatır,
olayları emit ile yazar, hepsi sonuçlanana (ya da --wait dolana) kadar izler, sonunda ucu ve işlerini siler.
Çalışan başka bir worker webhook işlerini kapmasın: bu kodla yeniden başlatılmış worker varsa önce durdur.
"""
import argparse
import json
import os
import socket
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, func, select, text, tuple_
from sqlalchemy.orm import Session

from app.core.db import SessionLocal, require_owner_engine, tenant_id_by_slug, tenant_session
from app.core.tenancy import set_tenant
from app.models.enums import DeliveryStatus, JobStatus
from app.models.tables import Job, Plan, WebhookDelivery, WebhookEndpoint
from app.services import csv_io, webhooks

REPORTS = Path(__file__).resolve().parent.parent / "eval" / "reports"
PY = sys.executable


def _pct(xs: list[float], p: float) -> float | None:
    return round(statistics.quantiles(xs, n=100)[p - 1], 3) if len(xs) >= 2 else (xs[0] if xs else None)


def _wait_port(port: int, timeout: float = 20) -> None:
    end = time.time() + timeout
    while time.time() < end:
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.2)
    raise RuntimeError(f"örnek sunucu {port} portunda açılmadı")


def load(tenant: int, events: int, fail_rate: float, port: int, wait: int, concurrency: int) -> dict:
    with tenant_session(tenant) as s:
        ep = WebhookEndpoint(url=f"http://127.0.0.1:{port}/hook", events=list(webhooks.EVENTS), active=True,
                             secret_version=1)
        s.add(ep)
        s.commit()
        ep_id, secret = ep.id, webhooks.secret_for(tenant, ep.id, 1)
    REPORTS.mkdir(exist_ok=True)
    log = open(REPORTS / "webhooks-worker.log", "w", encoding="utf-8")
    server = subprocess.Popen([PY, "-m", "uvicorn", "examples.tenant_server.app:app", "--port", str(port),
                               "--log-level", "warning"],
                              env=os.environ | {"TENANT_WEBHOOK_SECRET": secret, "TENANT_FAIL_RATE": str(fail_rate)})
    worker = subprocess.Popen([PY, "-m", "app.worker", "--concurrency", str(concurrency)],
                              env=os.environ | {"WEBHOOK_ALLOW_HTTP_LOCAL": "1"}, stdout=log, stderr=log)
    ids: list = []
    try:
        _wait_port(port)
        t0 = time.time()
        with tenant_session(tenant) as s:
            for i in range(0, events, 100):  # 100'lük partiler: her parti bir onay transaction'ı gibi
                for n in range(i, min(i + 100, events)):
                    ids += [d.id for d in webhooks.emit(s, "reply.approved", {"ticket_id": n, "body": "yük testi"})]
                s.commit()
        emit_s = time.time() - t0
        peak, samples = 0, []
        while time.time() - t0 < wait:
            with tenant_session(tenant) as s:
                queued = s.scalar(select(func.count()).select_from(Job).where(
                    Job.kind == "webhook", Job.status == JobStatus.QUEUED, Job.run_after <= func.now()))
                by = dict(s.execute(select(WebhookDelivery.status, func.count()).where(
                    WebhookDelivery.endpoint_id == ep_id).group_by(WebhookDelivery.status)).all())
            peak = max(peak, queued)
            samples.append({"t": round(time.time() - t0, 1), "queued_due": queued, **{str(k): v for k, v in by.items()}})
            if not by.get(DeliveryStatus.PENDING):
                break
            time.sleep(1)
        with tenant_session(tenant) as s:
            rows = s.execute(select(WebhookDelivery.status, WebhookDelivery.attempts, WebhookDelivery.created_at,
                                    WebhookDelivery.delivered_at).where(WebhookDelivery.endpoint_id == ep_id)).all()
    finally:
        worker.terminate()
        server.terminate()
        worker.wait(10)
        server.wait(10)
        log.close()
        with tenant_session(tenant) as s:  # ölçüm verisi kalmasın: uç (teslimatlar FK ile) + işler
            s.execute(delete(Job).where(Job.kind == "webhook", Job.payload["delivery_id"].astext.in_([str(i) for i in ids])))
            s.execute(delete(WebhookEndpoint).where(WebhookEndpoint.id == ep_id))
            s.commit()
    first = [(r.delivered_at - r.created_at).total_seconds() for r in rows if r.status == DeliveryStatus.DELIVERED
             and r.attempts == 1]
    total = len(rows)
    return {
        "events": events, "fail_rate": fail_rate, "concurrency": concurrency, "emit_seconds": round(emit_s, 2),
        "first_attempt_ok": round(len(first) / total, 3) if total else None,
        "first_attempt_latency_s": {"p50": _pct(first, 50), "p95": _pct(first, 95)},
        "queue_peak_due": peak,
        "final": {str(k): sum(1 for r in rows if r.status == k) for k in DeliveryStatus},
        "delivered_ratio": round(sum(r.status == DeliveryStatus.DELIVERED for r in rows) / total, 4) if total else None,
        "max_attempts": max((r.attempts for r in rows), default=0),
        "elapsed_s": samples[-1]["t"] if samples else None,
    }


def _owner_session(tenant: int) -> tuple:
    """Sahip bağlantısında transaction, uygulama rolüne geçilir (RLS gerçek); sonunda geri alınır (conftest deseni)."""
    conn = require_owner_engine().connect()
    trans = conn.begin()
    conn.execute(text("SET LOCAL ROLE opsagent_app"))
    s = Session(bind=conn, join_transaction_mode="create_savepoint")
    set_tenant(s, tenant)
    return conn, trans, s


def explain(tenant: int, n: int) -> dict:
    conn, trans, s = _owner_session(tenant)
    try:
        ep = WebhookEndpoint(url="https://hooks.example.com/x", events=["reply.approved"], active=True, secret_version=1)
        s.add(ep)
        s.flush()
        s.execute(text("""INSERT INTO webhook_deliveries (id, endpoint_id, event, payload, status, attempts, created_at)
                          SELECT gen_random_uuid(), :e, 'reply.approved', '{}'::jsonb, 'DELIVERED', 1,
                                 now() - make_interval(secs => g) FROM generate_series(1, :n) g"""), {"e": ep.id, "n": n})
        conn.execute(text("RESET ROLE"))
        conn.execute(text("ANALYZE webhook_deliveries"))  # sahip olarak; transaction'la geri alınır
        conn.execute(text("SET LOCAL ROLE opsagent_app"))
        mid = s.scalar(select(WebhookDelivery.id).where(WebhookDelivery.endpoint_id == ep.id)
                       .order_by(WebhookDelivery.created_at.desc()).offset(n // 2).limit(1))
        plans = {}
        for name, before in (("ilk sayfa", None), ("orta sayfa (cursor)", mid)):
            stmt = (select(WebhookDelivery).where(WebhookDelivery.endpoint_id == ep.id)
                    .order_by(WebhookDelivery.created_at.desc(), WebhookDelivery.id.desc()).limit(50))
            if before is not None:
                cur = s.get(WebhookDelivery, before)
                stmt = stmt.where(tuple_(WebhookDelivery.created_at, WebhookDelivery.id) < (cur.created_at, cur.id))
            sql = stmt.compile(conn, compile_kwargs={"literal_binds": True})
            plans[name] = [r[0] for r in s.execute(text(f"EXPLAIN (ANALYZE, BUFFERS) {sql}"))]
        return {"rows": n, "plans": plans}
    finally:
        s.close()
        trans.rollback()
        conn.close()


def csv_timing(tenant: int, rows: int) -> dict:
    conn, trans, s = _owner_session(tenant)
    try:
        codes = list(s.scalars(select(Plan.code)))
        body = "email,company_name,contact_name,phone,plan_code\n" + "".join(
            f"olcum{i}@example.com,Ölçüm {i} Ltd,Kişi {i},0555 000 {i:05d},{codes[i % len(codes)]}\n" for i in range(rows))
        data = body.encode()
        out = {"rows": rows, "bytes": len(data)}
        for label, dry in (("dry_run", True), ("kayıt", False)):
            t = time.perf_counter()
            r = csv_io.import_customers(s, data, dry_run=dry, changed_by="loadtest")
            out[label] = {"seconds": round(time.perf_counter() - t, 2), "created": r.created, "errors": len(r.errors)}
        t = time.perf_counter()
        size = sum(len(x) for x in csv_io.export_customers(s))
        out["export"] = {"seconds": round(time.perf_counter() - t, 2), "chars": size}
        return out
    finally:
        s.close()
        trans.rollback()
        conn.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tenant", default="defterix")
    ap.add_argument("--events", type=int, default=2000)
    ap.add_argument("--fail-rate", type=float, default=0.2)
    ap.add_argument("--port", type=int, default=8020)
    ap.add_argument("--wait", type=int, default=480, help="en fazla bu kadar saniye izle (1 dk ve 5 dk denemeleri)")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--explain", action="store_true")
    ap.add_argument("--csv", action="store_true")
    ap.add_argument("--rows", type=int, default=100_000)
    a = ap.parse_args()
    with SessionLocal() as s:
        tenant = tenant_id_by_slug(s, a.tenant)
    if a.explain:
        result = explain(tenant, a.rows)
    elif a.csv:
        result = csv_timing(tenant, min(a.rows, csv_io.MAX_ROWS))
    else:
        result = load(tenant, a.events, a.fail_rate, a.port, a.wait, a.concurrency)
    REPORTS.mkdir(exist_ok=True)
    kind = "explain" if a.explain else "csv" if a.csv else "load"
    path = REPORTS / f"webhooks-{kind}-{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
    print(f"rapor: {path}")


if __name__ == "__main__":
    main()
