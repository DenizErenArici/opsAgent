"""python -m loadtest.explain --label before

Sıcak sorgular servislerin gerçekten ürettiği SQL'le yakalanır (elle yazılan kopya zamanla
koddan ayrılır), sonra her biri EXPLAIN (ANALYZE, BUFFERS) ile çalıştırılır. Okuma amaçlı:
yazma yapan servis çağrılmaz; yine de her şey geri alınan bir transaction'da.
"""
import argparse
import re
from datetime import timedelta
from pathlib import Path

from sqlalchemy import event

from app.core.db import SessionLocal, engine
from app.models.enums import TicketStatus
from app.services import customers, docs, jobs, tickets
from seed.facts import NOW

VECTOR = re.compile(r"'\[[^\]]{200,}\]'::vector")
REPORTS = Path(__file__).resolve().parent.parent / "eval" / "reports"

CASES = {
    "talep listesi (filtresiz, ilk sayfa)": lambda s: tickets.search_tickets(s, limit=50),
    "talep listesi (OPEN)": lambda s: tickets.search_tickets(s, status=TicketStatus.OPEN, limit=50),
    "talep listesi (derin sayfa, offset 2000)": lambda s: tickets.search_tickets(s, limit=50, offset=2000),
    "talep listesi (çok derin sayfa, offset 50000)": lambda s: tickets.search_tickets(s, limit=50, offset=50_000),
    "talep arama (q=e-fatura)": lambda s: tickets.search_tickets(s, q="e-fatura", limit=50),
    "talep arama (nadir kelime)": lambda s: tickets.search_tickets(s, q="DFX2026000123", limit=50),
    "bu hafta açılanlar": lambda s: tickets.search_tickets(s, created_from=NOW - timedelta(days=7), limit=50),
    "müşterinin talepleri": lambda s: tickets.search_tickets(s, customer_id=4242, limit=50),
    "talep detayı + mesajlar": lambda s: tickets.get_ticket(s, 50_000),
    "müşteri + aktif plan": lambda s: customers.get_customer_with_plan(s, 4242),
    "iş kuyruğu claim": lambda s: jobs.claim(s, ["agent_run", "agent_continue", "reindex_article"]),
    "doküman arama (vektör)": lambda s: docs.search(s, "iade süresi kaç gün"),
}


def capture(fn) -> list[tuple[str, dict]]:
    """fn'in çalıştırdığı SELECT'leri (SQL + parametre) yakalar; fn'in transaction'ı geri alınır."""
    seen = []

    def hook(conn, cursor, statement, params, context, executemany):
        if statement.lstrip().upper().startswith(("SELECT", "WITH")):
            seen.append((statement, params))

    event.listen(engine, "before_cursor_execute", hook)
    try:
        with SessionLocal() as s:
            fn(s)
            s.rollback()
    finally:
        event.remove(engine, "before_cursor_execute", hook)
    return seen


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--label", default="run")
    a = p.parse_args()
    lines = []
    for name, fn in CASES.items():
        for i, (sql, params) in enumerate(capture(fn)):
            with engine.connect() as conn:
                # psycopg'nin %(x)s parametreleri aynen geçer; EXPLAIN ANALYZE sorguyu gerçekten çalıştırır.
                plan = conn.exec_driver_sql(f"EXPLAIN (ANALYZE, BUFFERS) {sql}", params).scalars().all()
                conn.rollback()
            total = next((ln for ln in plan if ln.startswith("Execution Time")), "")
            seq = [ln.strip() for ln in plan if "Seq Scan" in ln]
            lines.append(f"## {name} [{i + 1}] — {total}" + (f" — SEQ SCAN: {seq}" if seq else ""))
            # 1024 sayılık sorgu vektörü raporu okunmaz yapar.
            lines += ["    " + VECTOR.sub("'[...]'::vector", ln) for ln in plan] + [""]
            print(f"{name:42} [{i + 1}] {total:28} {'SEQ SCAN' if seq else ''}")
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"explain-{a.label}.txt"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nayrıntı: {out}")


if __name__ == "__main__":
    main()
