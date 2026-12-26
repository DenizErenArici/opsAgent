"""Aşama 5c Task 2: crawl_sources tablosu, makale kaynağı (manual / crawl)."""
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.tenancy import set_tenant
from app.models.enums import ArticleKind, ArticleSource, ArticleStatus
from app.models.tables import Article, CrawlSource


def test_crawl_source_defaults(db):
    src = CrawlSource(start_url="https://help.example.com/")
    db.add(src)
    db.flush()
    db.refresh(src)
    assert (src.active, src.max_pages, src.max_depth, src.interval_days, src.pages_seen) == (True, 200, 3, 7, 0)
    assert src.last_started_at is None and src.last_status is None


def test_one_source_per_tenant(db):
    db.add(CrawlSource(start_url="https://a.example.com/"))
    db.flush()
    db.add(CrawlSource(start_url="https://b.example.com/"))
    with pytest.raises(IntegrityError):
        db.flush()


@pytest.mark.parametrize("field,value", [("max_pages", 0), ("max_pages", 1001), ("max_depth", 6),
                                         ("max_depth", -1), ("interval_days", 0), ("interval_days", 31)])
def test_limits_checked(db, field, value):
    db.add(CrawlSource(start_url="https://a.example.com/", **{field: value}))
    with pytest.raises(IntegrityError):
        db.flush()


def test_crawl_source_rls(tenant2, db):
    set_tenant(db, tenant2)
    db.add(CrawlSource(start_url="https://rezervix.example.com/"))
    db.flush()
    set_tenant(db, 1)
    assert db.scalars(select(CrawlSource)).all() == []


def test_article_source_default_manual_and_url_unique(db):
    a = Article(slug="elle", title="Elle", body="b", kind=ArticleKind.HELP, status=ArticleStatus.PUBLISHED)
    db.add(a)
    db.flush()
    db.refresh(a)
    assert a.source == ArticleSource.MANUAL and a.source_url is None
    for slug in ("t1", "t2"):
        db.add(Article(slug=slug, title=slug, body="b", kind=ArticleKind.HELP, source=ArticleSource.CRAWL,
                       source_url="https://help.example.com/a"))
    with pytest.raises(IntegrityError):
        db.flush()
