"""Makaleler: liste, detay, oluşturma, güncelleme."""
import pytest

from app.core.errors import ConflictError, NotFoundError
from app.models.enums import ArticleKind, ArticleStatus
from app.schemas.article import ArticleIn
from app.services import articles as articles_service

NEW = {"slug": "yeni-makale", "title": "Yeni", "body": "Metin", "kind": "HELP", "status": "DRAFT"}


def test_list_published_articles(client):
    data = client.get("/api/v1/articles", params={"status": "PUBLISHED"}).json()["data"]
    assert len(data) == 32 and all(a["status"] == "PUBLISHED" for a in data)


def test_list_policy_articles(db):
    arts = articles_service.list_articles(db, kind=ArticleKind.POLICY)
    assert len(arts) == 5


def test_get_article(client):
    d = client.get("/api/v1/articles/1").json()["data"]
    assert d["slug"] == "iade-politikasi" and d["updated_at"]


def test_get_article_404(client):
    r = client.get("/api/v1/articles/9999")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


def test_create_article_201(client):
    r = client.post("/api/v1/articles", json=NEW)
    assert r.status_code == 201
    from seed.rezervix import ID_OFFSET
    # Seed id'leri elle verdi; sayaç ileri alınmış olmalı. Sayaç kiracılar arasında ortak: en büyük
    # seed id'si Rezervix'in 6. makalesi.
    assert r.json()["data"]["id"] == ID_OFFSET + 7


def test_create_duplicate_slug_409(client):
    r = client.post("/api/v1/articles", json={**NEW, "slug": "iade-politikasi"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CONFLICT"


def test_create_bad_slug_422(client):
    assert client.post("/api/v1/articles", json={**NEW, "slug": "Boşluk Var"}).status_code == 422


def test_update_article(client):
    r = client.put("/api/v1/articles/1",
                   json={**NEW, "slug": "iade-politikasi", "title": "İade v2", "kind": "POLICY"})
    assert r.status_code == 200 and r.json()["data"]["title"] == "İade v2"
    assert client.get("/api/v1/articles/1").json()["data"]["title"] == "İade v2"


def test_update_to_taken_slug_409(client):
    r = client.put("/api/v1/articles/1", json={**NEW, "slug": "sla"})
    assert r.status_code == 409


def test_update_unknown_article_404(db):
    with pytest.raises(NotFoundError):
        articles_service.update_article(db, 9999, ArticleIn(**NEW))


def test_create_conflict_service(db):
    with pytest.raises(ConflictError):
        articles_service.create_article(db, ArticleIn(**{**NEW, "slug": "sla"}))


def test_publish_draft(db):
    draft = articles_service.list_articles(db, status=ArticleStatus.DRAFT)[0]
    data = ArticleIn(slug=draft.slug, title=draft.title, body=draft.body,
                     kind=draft.kind, status=ArticleStatus.PUBLISHED)
    assert articles_service.update_article(db, draft.id, data).status == ArticleStatus.PUBLISHED


def test_save_from_an_old_page_is_rejected(client, db):
    from datetime import timedelta

    from app.models.tables import Article
    a = client.get("/api/v1/articles/1").json()["data"]
    body = {k: a[k] for k in ("slug", "title", "kind", "status")}
    ok = client.put("/api/v1/articles/1", json={**body, "body": "Ayşe'nin metni", "seen_updated_at": a["updated_at"]})
    assert ok.status_code == 200
    db.get(Article, 1).updated_at += timedelta(seconds=5)  # testte saat transaction içinde sabit
    db.commit()
    late = client.put("/api/v1/articles/1", json={**body, "body": "Ali'nin metni", "seen_updated_at": a["updated_at"]})
    assert late.status_code == 409
    assert client.get("/api/v1/articles/1").json()["data"]["body"] == "Ayşe'nin metni"
