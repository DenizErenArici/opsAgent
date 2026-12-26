"""Tarama ölçümü (Aşama 5c).

    python -m loadtest.crawl [--tenant defterix] [--filler 500]

Örnek yardım merkezi (examples/help_site) geçici klasöre üretilir ve süreç içinde 127.0.0.1'de sunulur.
Gerçek getirici (egress.safe_request, IP sabitlemeli) ile iki tarama: ilk (hepsi yeni) ve ikinci
(hiçbiri değişmemiş). İstek arası bekleme 0 (sunucu yerel); gerçek tarama süresi ≈ sayfa x DELAY.
Sonunda `articles (tenant_id, source_url)` aramasının EXPLAIN'i. Her şey tek transaction'da, sonunda
GERİ ALINIR: dev veritabanında makale ya da iş kalmaz.
"""
import argparse
import functools
import os
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from sqlalchemy import func, select, text

from app.core.db import tenant_session_by_slug
from app.models.enums import ArticleSource
from app.models.tables import Article
from app.services import crawler
from examples.help_site.build import build


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tenant", default="defterix")
    ap.add_argument("--filler", type=int, default=500)
    a = ap.parse_args()
    os.environ["EGRESS_ALLOW_HTTP_LOCAL"] = "1"  # sadece bu süreç: yerel http sunucusu
    with tempfile.TemporaryDirectory() as d:
        server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=d))
        base = f"http://127.0.0.1:{server.server_address[1]}"
        pages = len(build(Path(d), filler=a.filler, base=base))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        s = tenant_session_by_slug(a.tenant)
        try:
            src = crawler.save_source(s, start_url=f"{base}/", active=True, max_pages=1000, max_depth=3, interval_days=7)
            for label in ("ilk tarama (hepsi yeni)", "ikinci tarama (değişmemiş)"):
                t0 = time.perf_counter()
                crawler.crawl(s, {"source_id": src.id}, sleep=lambda _: None)
                dt = time.perf_counter() - t0
                print(f"{label}: {src.pages_seen} sayfa, {src.pages_changed} değişti, {dt:.1f} sn "
                      f"({src.pages_seen / dt:.0f} sayfa/sn); durum {src.last_status}")
            n = s.scalar(select(func.count()).select_from(Article).where(Article.source == ArticleSource.CRAWL))
            print(f"sitemap {pages} adres; taranan makale {n}; 1 sn bekleme ile gerçek süre ≈ {pages / 60:.0f} dk")
            plan = s.execute(text("EXPLAIN (ANALYZE, BUFFERS) SELECT id FROM articles WHERE source_url = :u"),
                             {"u": f"{base}/yardim/dolgu-1.html"}).scalars().all()
            print("\n".join(plan))
        finally:
            s.rollback()
            s.close()
            server.shutdown()


if __name__ == "__main__":
    main()
