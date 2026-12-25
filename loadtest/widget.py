"""Widget gönderimi ölçümü (Aşama 5b, spec §6.7).

    python -m loadtest.widget [--tenant defterix] [--n 200] [--ips 20] [--known 20]

Servis düzeyinde (intake.submit), tek transaction içinde; sonunda GERİ ALINIR: geliştirme DB'sinde talep,
gönderim, iş ya da hız sınırı sayacı kalmaz. E-posta sahte göndericiye düşer (konsola basılmaz).
HTTP katmanı (Origin, başlıklar) testlerde: tests/test_widget_routes.py.

Ölçülen: tanınmayan e-posta gönderimi (doğrulama yolu) gecikmesi, IP sınırının devreye girmesi
(--ips x 5 kabul, kalanı 429), bilinen müşteri yolu (tekrar kontrolü embedding'i + talep + ajan işi).
"""
import argparse
import json
import os
import statistics
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["MAILER"] = "fake"  # app import edilmeden önce: 200 doğrulama e-postası konsola basılmasın

from sqlalchemy import select  # noqa: E402

from app.core.db import SessionLocal, tenant_id_by_slug  # noqa: E402
from app.core.errors import TooManyRequestsError  # noqa: E402
from app.core.tenancy import set_tenant  # noqa: E402
from app.models.tables import Customer  # noqa: E402
from app.services import intake  # noqa: E402

REPORTS = Path(__file__).parent.parent / "eval" / "reports"


def _pct(xs: list[float], p: float) -> float | None:
    return round(statistics.quantiles(xs, n=100)[p - 1], 1) if len(xs) >= 2 else (round(xs[0], 1) if xs else None)


def _data(email: str, i: int) -> intake.SubmissionIn:
    now = datetime.now(timezone.utc)
    return intake.SubmissionIn(email=email, contact_name="Yük Testi", company_name="Yük Ltd",
                               subject=f"Yük testi talebi {i}", body=f"Fatura {i} iki kez kesildi, kontrol eder misiniz?",
                               category="BILLING", stamp=intake.form_stamp(now - timedelta(seconds=10)))


def run(slug: str, n: int, ips: int, known: int) -> dict:
    s = SessionLocal()
    try:
        tenant = tenant_id_by_slug(s, slug)
        set_tenant(s, tenant)
        unknown_ms, accepted, limited = [], 0, 0
        for i in range(n):
            t0 = time.perf_counter()
            try:
                intake.submit(s, _data(f"yuk{i}@example.com", i), ip=f"203.0.113.{i % ips}",
                              tenant_slug=slug, now=datetime.now(timezone.utc))
                accepted += 1
            except TooManyRequestsError:
                limited += 1
            unknown_ms.append((time.perf_counter() - t0) * 1000)
        customers = s.scalars(select(Customer).order_by(Customer.id).limit(known)).all()
        known_ms = []
        for i, c in enumerate(customers):
            t0 = time.perf_counter()
            # Her müşteri iki kez: ikincisi tekrar kontrolünde birleşmeli (aynı metin).
            for _ in range(2):
                intake.submit(s, _data(c.email, i), ip=f"198.51.100.{i}", tenant_slug=slug,
                              now=datetime.now(timezone.utc))
            known_ms.append((time.perf_counter() - t0) * 1000 / 2)
        return {"tenant": slug, "unknown": {"n": n, "ips": ips, "accepted": accepted, "rate_limited": limited,
                                            "expected_accepted": min(n, ips * 5),
                                            "p50_ms": _pct(unknown_ms, 50), "p95_ms": _pct(unknown_ms, 95)},
                "known": {"customers": len(customers), "p50_ms": _pct(known_ms, 50), "p95_ms": _pct(known_ms, 95)},
                "note": "tek transaction, sonunda geri alındı"}
    finally:
        s.rollback()
        s.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tenant", default="defterix")
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--ips", type=int, default=20)
    ap.add_argument("--known", type=int, default=20)
    a = ap.parse_args()
    result = run(a.tenant, a.n, a.ips, a.known)
    REPORTS.mkdir(exist_ok=True)
    path = REPORTS / f"widget-load-{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    print(f"rapor: {path}")


if __name__ == "__main__":
    main()
