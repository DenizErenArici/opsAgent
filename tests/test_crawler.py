"""Aşama 5c Task 4: tarama işi. Ağ yok: sahte fetch bir sözlükten cevap verir."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.errors import ConflictError
from app.core.tenancy import set_tenant
from app.models.enums import ArticleKind, ArticleSource, ArticleStatus, JobStatus
from app.models.tables import Article, CrawlSource, Job
from app.schemas.article import ArticleIn
from app.services import articles, crawler, jobs

NOW = datetime.now(timezone.utc)  # sabit tarih olmaz: "7 gün sonra" bir gün geçmişe düşer, test kendiliğinden kırılır
BASE = "https://help.example.com"
HTML = "text/html"


def page(title, body, links=()):
    a = "".join(f'<a href="{u}">x</a>' for u in links)
    return f"<html><head><title>{title}</title></head><body><main><h1>{title}</h1><p>{body}</p></main>" \
           f"<nav>{a}</nav></body></html>"


class Site:
    def __init__(self, pages: dict):
        self.pages, self.calls = dict(pages), []

    def __call__(self, url):
        self.calls.append(url)
        got = self.pages.get(url, (404, HTML, ""))
        return got if len(got) == 4 else (*got, url)


def linked_site(**extra):
    return Site({
        f"{BASE}/robots.txt": (200, "text/plain", "User-agent: *\nDisallow: /internal/\n"),
        f"{BASE}/": (200, HTML, page("Yardım", "Başlıklar", ["/fatura.html", "/internal/gizli.html",
                                                           "https://other.example.com/x.html"])),
        f"{BASE}/fatura.html": (200, HTML, page("Fatura nasıl kesilir", "Faturalar menüsünden seçin.", ["/derin.html"])),
        f"{BASE}/internal/gizli.html": (200, HTML, page("Gizli", "iç sayfa")),
        f"{BASE}/derin.html": (200, HTML, page("Derin", "ikinci seviye")),
        **extra,
    })


def source(db, **kw) -> CrawlSource:
    src = CrawlSource(start_url=f"{BASE}/", **kw)
    db.add(src)
    db.flush()
    return src


def run(db, src, site, *, now=NOW):
    sleeps = []
    crawler.crawl(db, {"source_id": src.id}, fetch=site, sleep=sleeps.append, now=now)
    return sleeps


def crawled(db) -> dict[str, Article]:
    return {a.source_url: a for a in db.scalars(select(Article).where(Article.source == ArticleSource.CRAWL))}


def jobs_of(db, kind):
    return list(db.scalars(select(Job).where(Job.kind == kind, Job.status == JobStatus.QUEUED)))


def test_follows_links_respects_robots_host_and_depth(db):
    src = source(db, max_depth=1)
    site = linked_site()
    sleeps = run(db, src, site)
    got = crawled(db)
    assert set(got) == {f"{BASE}/", f"{BASE}/fatura.html"}  # robots yasağı, başka alan adı, derinlik 2 yok
    assert f"{BASE}/internal/gizli.html" not in site.calls and "https://other.example.com/x.html" not in site.calls
    a = got[f"{BASE}/fatura.html"]
    assert (a.title, a.kind, a.status) == ("Fatura nasıl kesilir", ArticleKind.HELP, ArticleStatus.PUBLISHED)
    assert a.body == "Fatura nasıl kesilir\n\nFaturalar menüsünden seçin."
    assert len(sleeps) == len(site.calls) - 1 and set(sleeps) == {crawler.DELAY}
    assert (src.last_status, src.pages_seen, src.pages_changed) == ("OK", 2, 2)


def test_sitemap_used_instead_of_links(db):
    src = source(db)
    sitemap = (f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
               f'<url><loc>{BASE}/derin.html</loc></url><url><loc>https://other.example.com/a</loc></url></urlset>')
    site = linked_site(**{f"{BASE}/sitemap.xml": (200, "application/xml", sitemap)})
    run(db, src, site)
    assert set(crawled(db)) == {f"{BASE}/derin.html"}


def test_unchanged_page_not_reindexed_changed_page_is(db):
    src = source(db, max_depth=1)
    run(db, src, linked_site())
    before = len(jobs_of(db, "reindex_article"))
    run(db, src, linked_site(), now=NOW + timedelta(days=7))
    assert len(jobs_of(db, "reindex_article")) == before and src.pages_changed == 0
    changed = linked_site(**{f"{BASE}/fatura.html": (200, HTML, page("Fatura nasıl kesilir", "Yeni adım."))})
    run(db, src, changed, now=NOW + timedelta(days=14))
    assert crawled(db)[f"{BASE}/fatura.html"].body.endswith("Yeni adım.")
    assert len(jobs_of(db, "reindex_article")) == before + 1 and src.pages_changed == 1


def test_missing_page_unpublished_only_when_crawl_complete(db):
    src = source(db, max_depth=2)
    run(db, src, linked_site())
    gone = linked_site(**{f"{BASE}/derin.html": (404, HTML, "")})
    src.max_pages = 2  # sınıra takılan tarama: derin.html görülmese de kaldırılmaz
    run(db, src, gone, now=NOW + timedelta(days=1))
    assert src.last_status == "LIMIT" and crawled(db)[f"{BASE}/derin.html"].status == ArticleStatus.PUBLISHED
    src.max_pages = 200
    run(db, src, gone, now=NOW + timedelta(days=2))
    assert crawled(db)[f"{BASE}/derin.html"].status == ArticleStatus.DRAFT and src.pages_removed == 1
    assert src.last_status == "OK"


def test_site_down_removes_nothing(db):
    src = source(db, max_depth=1)
    run(db, src, linked_site())
    run(db, src, Site({}), now=NOW + timedelta(days=1))
    assert src.last_status == "FAILED" and src.last_error
    assert all(a.status == ArticleStatus.PUBLISHED for a in crawled(db).values())


def test_slug_collision_with_manual_article(db):
    manual = articles.create_article(db, ArticleIn(slug="fatura", title="Elle", body="elle yazıldı",
                                                   kind=ArticleKind.HELP, status=ArticleStatus.PUBLISHED))
    src = source(db, max_depth=1)
    run(db, src, linked_site())
    a = crawled(db)[f"{BASE}/fatura.html"]
    assert a.slug == "fatura-2" and manual.body == "elle yazıldı" and manual.source == ArticleSource.MANUAL


def test_non_html_and_empty_skipped(db):
    src = source(db, max_depth=1)
    site = linked_site(**{f"{BASE}/fatura.html": (200, "application/pdf", "%PDF")})
    run(db, src, site)
    assert set(crawled(db)) == {f"{BASE}/"}


def test_schedules_next_crawl_once_and_inactive_does_nothing(db):
    src = source(db, max_depth=0, interval_days=7)
    run(db, src, linked_site())
    [job] = jobs_of(db, "crawl")
    assert job.payload == {"source_id": src.id} and job.run_after == NOW + timedelta(days=7)
    crawler.run_now(db)  # elle başlatılan tarama ikinci bir haftalık zincir açmaz
    run(db, src, linked_site(), now=NOW + timedelta(hours=1))
    assert len(jobs_of(db, "crawl")) == 2  # haftalık + az önceki "şimdi tara" (henüz worker almadı)
    src.active = False
    calls = linked_site()
    run(db, src, calls)
    assert calls.calls == []


def test_other_tenant_untouched(tenant2, db):
    set_tenant(db, tenant2)
    db.add(Article(slug="fatura", title="R", body="rezervix", kind=ArticleKind.HELP, source=ArticleSource.CRAWL,
                   source_url=f"{BASE}/fatura.html", status=ArticleStatus.PUBLISHED))
    db.flush()
    set_tenant(db, 1)
    src = source(db, max_depth=1)
    run(db, src, linked_site())
    set_tenant(db, tenant2)
    [r] = db.scalars(select(Article).where(Article.slug == "fatura")).all()
    assert r.body == "rezervix" and r.status == ArticleStatus.PUBLISHED


def test_crawled_article_not_editable_but_can_be_unpublished(db):
    src = source(db, max_depth=0)
    run(db, src, linked_site())
    a = crawled(db)[f"{BASE}/"]
    data = ArticleIn(slug=a.slug, title="Değişti", body=a.body, kind=a.kind, status=a.status)
    with pytest.raises(ConflictError):
        articles.update_article(db, a.id, data)
    articles.update_article(db, a.id, data.model_copy(update={"title": a.title, "status": ArticleStatus.DRAFT}))
    assert a.status == ArticleStatus.DRAFT
    run(db, src, linked_site(), now=NOW + timedelta(days=7))  # tarayıcı kullanıcının kaldırdığını geri açmaz
    assert a.status == ArticleStatus.DRAFT


def test_save_source_checks_url(db):
    from app.core.errors import AppError
    with pytest.raises(AppError, match="https"):
        crawler.save_source(db, start_url="http://10.0.0.5/")


def test_http_fetch_size_cap_and_content_type(monkeypatch):
    import httpx
    sent = {}

    def fake(method, url, **kw):
        sent.update(kw)
        body = b"x" * (crawler.MAX_BYTES + 1) if "big" in url else "<p>ğ</p>".encode()
        return httpx.Response(200, content=body, headers={"content-type": "text/html; charset=utf-8"})
    monkeypatch.setattr(crawler, "safe_request", fake)
    assert crawler.http_fetch("https://help.example.com/big")[:3] == (413, "text/html", "")
    assert crawler.http_fetch("https://help.example.com/ok") == (200, "text/html", "<p>ğ</p>", "https://help.example.com/ok")
    assert sent["headers"]["user-agent"].startswith("OpsAgentBot")


# ---------- İnceleme düzeltmeleri (5c code-review) ----------

def test_transient_error_keeps_article_published(db):
    src = source(db, max_depth=1)
    run(db, src, linked_site())
    flaky = linked_site(**{f"{BASE}/fatura.html": (503, HTML, "")})
    run(db, src, flaky, now=NOW + timedelta(days=7))
    assert src.last_status == "OK" and crawled(db)[f"{BASE}/fatura.html"].status == ArticleStatus.PUBLISHED
    assert src.pages_removed == 0


def test_unlinked_page_removed_after_complete_crawl(db):
    src = source(db, max_depth=1)
    run(db, src, linked_site())
    unlinked = linked_site(**{f"{BASE}/": (200, HTML, page("Yardım", "Başlıklar", []))})
    run(db, src, unlinked, now=NOW + timedelta(days=7))
    assert crawled(db)[f"{BASE}/fatura.html"].status == ArticleStatus.DRAFT and src.pages_removed == 1


def test_scope_limited_to_start_path(db):
    src = CrawlSource(start_url=f"{BASE}/help/", max_depth=2)
    db.add(src)
    db.flush()
    site = Site({
        f"{BASE}/help/": (200, HTML, page("Yardım", "giriş", ["/help/a.html", "/blog/b.html", "/helpdesk.html"])),
        f"{BASE}/help/a.html": (200, HTML, page("A", "a metni")),
        f"{BASE}/blog/b.html": (200, HTML, page("B", "blog")),
        f"{BASE}/helpdesk.html": (200, HTML, page("H", "başka")),
    })
    run(db, src, site)
    assert set(crawled(db)) == {f"{BASE}/help/", f"{BASE}/help/a.html"}


def test_sitemap_index_followed(db):
    src = source(db)
    ns = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
    site = linked_site(**{
        f"{BASE}/sitemap.xml": (200, "application/xml", f'<sitemapindex {ns}><sitemap><loc>{BASE}/sm-1.xml</loc></sitemap></sitemapindex>'),
        f"{BASE}/sm-1.xml": (200, "application/xml", f'<urlset {ns}><url><loc>{BASE}/derin.html</loc></url></urlset>'),
    })
    run(db, src, site)
    assert set(crawled(db)) == {f"{BASE}/derin.html"}


def test_redirect_final_url_is_key_and_offsite_dropped(db):
    src = source(db, max_depth=2)
    site = Site({
        f"{BASE}/": (200, HTML, page("Yardım", "giriş", ["/docs", "/disari.html"])),
        f"{BASE}/docs": (200, HTML, page("Docs", "doküman", ["fatura.html"]), f"{BASE}/docs/"),
        f"{BASE}/docs/fatura.html": (200, HTML, page("Fatura", "fatura metni")),
        f"{BASE}/disari.html": (200, HTML, page("Dış", "başka site"), "https://other.example.com/x"),
    })
    run(db, src, site)
    assert set(crawled(db)) == {f"{BASE}/", f"{BASE}/docs/", f"{BASE}/docs/fatura.html"}


def test_run_now_refuses_when_crawl_waiting(db):
    src = source(db)
    crawler.run_now(db)
    with pytest.raises(ConflictError):
        crawler.run_now(db)
    assert src.id


def test_save_source_schedules_first_crawl_and_reactivation(db, monkeypatch):
    monkeypatch.setattr(crawler, "check_url", lambda url: "93.184.216.34")
    src = crawler.save_source(db, start_url=f"{BASE}/", active=True)
    assert [j.payload for j in jobs_of(db, "crawl")] == [{"source_id": src.id}]
    crawler.save_source(db, active=True)  # zaten sırada: ikinci iş yok
    assert len(jobs_of(db, "crawl")) == 1


def test_bad_page_does_not_kill_crawl_or_chain(db, monkeypatch):
    src = source(db, max_depth=1)
    real = crawler._upsert

    def boom(s, url, title, body):
        if url.endswith("fatura.html"):
            raise ValueError("bozuk sayfa")
        return real(s, url, title, body)
    monkeypatch.setattr(crawler, "_upsert", boom)
    run(db, src, linked_site())
    assert set(crawled(db)) == {f"{BASE}/"} and src.last_status == "OK" and "bozuk sayfa" in src.last_error
    assert len(jobs_of(db, "crawl")) == 1


def test_overlong_url_skipped(db):
    src = source(db, max_depth=1)
    long = "/" + "a" * 1000 + ".html"
    site = linked_site(**{f"{BASE}/": (200, HTML, page("Yardım", "Başlıklar", [long]))})
    run(db, src, site)
    assert f"{BASE}{long}" not in site.calls


def test_crawl_deadline_stops_with_limit(db, monkeypatch):
    monkeypatch.setattr(crawler, "CRAWL_DEADLINE", 0)
    src = source(db, max_depth=1)
    run(db, src, linked_site())
    assert src.last_status == "LIMIT"


def test_crawled_article_status_change_with_crlf_body(db):
    src = source(db, max_depth=1)
    run(db, src, linked_site())
    a = crawled(db)[f"{BASE}/fatura.html"]
    form_body = a.body.replace("\n", "\r\n")  # tarayıcı formu satır sonlarını CRLF gönderir
    articles.update_article(db, a.id, ArticleIn(slug=a.slug, title=a.title, body=form_body, kind=a.kind,
                                                status=ArticleStatus.DRAFT))
    assert a.status == ArticleStatus.DRAFT and "\r" not in a.body


def test_crawl_does_not_lock_source_row(postgres):
    """Denetim (28 Aralık): tarama sürerken sahip ayarları kaydedebilsin. Eskiden tarama kaynak satırını
    transaction sonuna kadar FOR UPDATE ile tutuyordu; kaydetme taramanın bitmesini (2 saate kadar) bekliyordu.
    Sayfalar 200 döner: ilk sayfa kaydedilirken (savepoint) erken yazılan RUNNING satırı da kilitliyordu."""
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError

    from app.core.db import require_owner_engine, tenant_session
    owner = require_owner_engine()
    with owner.begin() as c:
        tid = c.execute(text("INSERT INTO tenants (slug, name, description, kind) "
                             "VALUES ('tarama-kilit', 'Tarama Kilit', '', 'SIGNUP') RETURNING id")).scalar()
        sid = c.execute(text("INSERT INTO crawl_sources (tenant_id, start_url, active, max_pages, max_depth, "
                             "interval_days, pages_seen, pages_changed, pages_removed) "
                             "VALUES (:t, :u, true, 200, 3, 7, 0, 0, 0) RETURNING id"),
                        {"t": tid, "u": f"{BASE}/"}).scalar()
    crawling, saver = tenant_session(tid), tenant_session(tid)
    site, blocked = linked_site(), []
    try:
        def fetch(url):  # her istekte: başka bağlantı kaynağı günceller (sahip ayar kaydediyor)
            try:
                saver.execute(text("SET LOCAL lock_timeout = '1s'"))
                saver.execute(text("UPDATE crawl_sources SET max_pages = max_pages WHERE id = :i"), {"i": sid})
            except OperationalError:  # tarayıcı içinde yakalanmasın diye burada kaydedilir
                blocked.append(url)
            saver.rollback()
            return site(url)
        crawler.crawl(crawling, {"source_id": sid}, fetch=fetch, sleep=lambda _: None, now=NOW)
        assert f"{BASE}/fatura.html" in site.calls  # ilk sayfa kaydedildikten sonra da istek gitti
        assert blocked == []
    finally:
        crawling.rollback()
        crawling.close()
        saver.close()
        with owner.begin() as c:
            c.execute(text("DELETE FROM tenants WHERE id = :t"), {"t": tid})


def test_same_source_not_crawled_twice_at_once(db):
    """Kaynak başına tek tarama: kilit başka bağlantıdaysa iş hiçbir şey yapmadan biter."""
    from sqlalchemy import text

    from app.core.db import engine
    src = source(db)
    site = linked_site()
    with engine.connect() as other:
        other.execute(text("SELECT pg_advisory_lock(:k, :i)"), {"k": crawler.CRAWL_LOCK, "i": src.id})
        try:
            run(db, src, site)
        finally:
            other.execute(text("SELECT pg_advisory_unlock(:k, :i)"), {"k": crawler.CRAWL_LOCK, "i": src.id})
    assert site.calls == [] and src.last_status is None


def test_redirect_that_drops_the_trailing_slash_stays_in_scope(db):
    # docs.github.com: /en/billing/ → /en/billing; kapsam dışı sayılıp bütün site atılıyordu (30 Aralık).
    src = CrawlSource(start_url=f"{BASE}/help/", max_depth=1)
    db.add(src)
    db.flush()
    run(db, src, Site({
        f"{BASE}/help/": (200, HTML, page("Yardım", "giriş", ["/help/a", "/helpdesk"]), f"{BASE}/help"),
        f"{BASE}/help/a": (200, HTML, page("A", "metin")),
        f"{BASE}/helpdesk": (200, HTML, page("Başka", "kapsam dışı")),
    }))
    assert set(crawled(db)) == {f"{BASE}/help", f"{BASE}/help/a"}


def test_abandoned_crawl_shows_error_and_keeps_the_weekly_chain(db):
    from app import worker
    src = source(db, interval_days=7)
    job = jobs.enqueue(db, "crawl", {"source_id": src.id})
    job.status = JobStatus.FAILED
    db.flush()
    worker._fail_run(db, job.payload, "RuntimeError: bellek")
    assert src.last_status == "FAILED" and "bellek" in src.last_error
    (nxt,) = jobs_of(db, "crawl")
    assert nxt.run_after > datetime.now(timezone.utc) + timedelta(days=6)


def test_stacked_compression_is_refused(monkeypatch):
    """İki kat gzip: birkaç yüz bayt yüzlerce MB olur ve ilk parça boyut sınırından önce belleğe açılır."""
    import gzip

    import httpx
    body = gzip.compress(gzip.compress(b"a" * 1_000_000))
    monkeypatch.setattr(crawler, "safe_request", lambda *a, **k: httpx.Response(
        200, headers={"content-type": "text/html", "content-encoding": "gzip, gzip"}, stream=httpx.ByteStream(body)))
    assert crawler.http_fetch("https://help.example.com/")[:3] == (413, "text/html", "")
