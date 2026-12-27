"""Aşama 5b Task 7: yazarken makale önerisi ve herkese açık makale sayfası."""
import pytest
from sqlalchemy import select

from app.models.enums import ArticleKind, ArticleStatus
from app.models.tables import Article
from app.services import docs, widget


@pytest.fixture
def key(db):
    docs.reindex_all(db)  # test verisinde indeks yok (test_docs.py deseni)
    widget.get_config(db)
    cfg = widget.update_config(db, enabled=True, allowed_origins=[])
    db.commit()
    return cfg.public_key


def _draft(db) -> Article:
    a = Article(slug="taslak-iade", title="Gizli taslak iade makalesi", kind=ArticleKind.HELP,
                status=ArticleStatus.DRAFT, body="İade süresi taslak metni. İade iade iade.")
    db.add(a)
    db.flush()
    docs.reindex_article(db, a)
    db.commit()
    return a


def test_suggest_returns_published_only(anon_client, db, key):
    _draft(db)
    r = anon_client.get(f"/w/{key}/suggest", params={"q": "iade süresi kaç gün"})
    assert r.status_code == 200
    items = r.json()["data"]
    assert items and all("taslak" not in i["url"] for i in items)
    assert all(i["url"].startswith(f"/w/{key}/a/") for i in items)


def _policy_slugs(db) -> set[str]:
    return set(db.scalars(select(Article.slug).where(Article.kind == ArticleKind.POLICY)))


def test_suggest_hides_policy_articles(anon_client, db, key):
    """İç politika makaleleri (iade, SLA, KVKK...) widget'ta önerilmez: sadece yardım makaleleri (güvenlik taraması 28 Aralık)."""
    items = anon_client.get(f"/w/{key}/suggest", params={"q": "iade süresi kaç gün"}).json()["data"]
    assert items and not {i["url"].rsplit("/", 1)[1] for i in items} & _policy_slugs(db)


def test_article_page_policy_404(anon_client, db, key):
    slug = sorted(_policy_slugs(db))[0]
    assert anon_client.get(f"/w/{key}/a/{slug}").status_code == 404


def test_suggest_max_three_unique(anon_client, key):
    items = anon_client.get(f"/w/{key}/suggest", params={"q": "fatura ödeme plan iade e-fatura"}).json()["data"]
    assert 1 <= len(items) <= 3 and len({i["url"] for i in items}) == len(items)


@pytest.mark.parametrize("q", ["", "ab", "x" * 201])
def test_suggest_short_or_long_query_empty(anon_client, key, q):
    assert anon_client.get(f"/w/{key}/suggest", params={"q": q}).json()["data"] == []


def test_suggest_rate_limit_61st_429(anon_client, key):
    for _ in range(60):
        assert anon_client.get(f"/w/{key}/suggest", params={"q": "ab"}).status_code == 200
    r = anon_client.get(f"/w/{key}/suggest", params={"q": "ab"})
    assert r.status_code == 429 and r.json()["success"] is False


def test_article_page_published(anon_client, db, key):
    a = db.scalars(select(Article).where(Article.status == ArticleStatus.PUBLISHED, Article.kind == ArticleKind.HELP)).first()
    r = anon_client.get(f"/w/{key}/a/{a.slug}")
    assert r.status_code == 200 and a.title in r.text and f'href="/w/{key}"' in r.text


def test_article_page_draft_404(anon_client, db, key):
    a = _draft(db)
    assert anon_client.get(f"/w/{key}/a/{a.slug}").status_code == 404


def test_article_page_escapes(anon_client, db, key):
    a = db.scalars(select(Article).where(Article.status == ArticleStatus.PUBLISHED, Article.kind == ArticleKind.HELP)).first()
    a.body = "Giriş paragrafı.\n\n<img src=x onerror=alert(1)>"
    db.commit()
    r = anon_client.get(f"/w/{key}/a/{a.slug}")
    assert "<img src=x" not in r.text and "&lt;img" in r.text


def test_search_without_rerank_skips_reranker(db, monkeypatch):
    called = []
    monkeypatch.setattr(docs, "get_reranker", lambda: called.append(1) or None)
    docs.search(db, "iade süresi", k=3, rerank=False)
    assert called == []
