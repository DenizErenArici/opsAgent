"""Yardım merkezi makaleleri. Yayındakiler RAG'in kaynağıdır (case §3.3)."""
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.models.enums import ArticleKind, ArticleSource, ArticleStatus
from app.models.tables import Article
from app.repositories import articles as repo
from app.schemas.article import ArticleIn
from app.services import audit, jobs


def list_articles(s: Session, *, status: ArticleStatus | None = None,
                  kind: ArticleKind | None = None) -> list[Article]:
    return repo.list_articles(s, status=status, kind=kind)


def get_article(s: Session, article_id: int, *, lock: bool = False) -> Article:
    article = repo.get(s, article_id, lock=lock)
    if article is None:
        raise NotFoundError(f"Makale {article_id} bulunamadı")
    return article


def _ensure_slug_free(s: Session, slug: str, own_id: int | None = None) -> None:
    # Önce sorguyla kontrol: anlaşılır 409 mesajı için. Veritabanındaki unique kısıtı
    # yine son güvence (aynı anda iki istek gelirse).
    other = repo.get_by_slug(s, slug)
    if other is not None and other.id != own_id:
        raise ConflictError(f"'{slug}' slug'ı başka bir makalede kullanılıyor")


def _snapshot(a: Article) -> dict:
    return {"title": a.title, "slug": a.slug, "kind": str(a.kind), "status": str(a.status), "body": a.body}


def create_article(s: Session, data: ArticleIn) -> Article:
    _ensure_slug_free(s, data.slug)
    article = Article(**data.model_dump())
    s.add(article)
    s.flush()
    s.refresh(article)  # updated_at veritabanında atanır
    audit.record(s, audit.ARTICLE_CREATED, "article", article.id, after=_snapshot(article))
    # İndeksleme kuyrukta: embedding modeli yavaş ya da bozuksa bile makale hemen kaydolur.
    jobs.enqueue(s, "reindex_article", {"article_id": article.id})
    return article


def update_article(s: Session, article_id: int, data: ArticleIn, *, seen: datetime | None = None) -> Article:
    """seen: editörün açtığı sürüm (updated_at); makale o zamandan beri değiştiyse ret (409)."""
    article = get_article(s, article_id, lock=True)  # kilit: aynı anda iki kayıt ikisi de eski sürümü görmesin
    if seen is not None and seen != article.updated_at:
        raise ConflictError("Siz düzenlerken başkası bu makaleyi değiştirdi. Metninizi kopyalayıp sayfayı yenileyin.")
    if article.source == ArticleSource.CRAWL:
        # Form satır sonlarını CRLF gönderir; karşılaştırma ve kayıt saklanan metinle (\n) yapılır.
        data = data.model_copy(update={"body": data.body.replace("\r\n", "\n")})
    if article.source == ArticleSource.CRAWL and (data.slug, data.title, data.body.strip(), data.kind) != (
            article.slug, article.title, article.body.strip(), article.kind):
        # Metin yardım merkezinden gelir; burada düzenlense sonraki taramada ezilirdi. Durum değişebilir.
        raise ConflictError("Taranan makale düzenlenemez; yalnızca yayından kaldırılabilir.")
    _ensure_slug_free(s, data.slug, own_id=article_id)
    before = _snapshot(article)
    for field, value in data.model_dump(include=set(ArticleIn.model_fields)).items():
        setattr(article, field, value)
    s.flush()
    s.refresh(article)
    audit.record(s, audit.ARTICLE_UPDATED, "article", article.id, before, _snapshot(article))
    # Sadece bu makalenin parçaları yenilenir (worker'da).
    jobs.enqueue(s, "reindex_article", {"article_id": article.id})
    return article


def delete_article(s: Session, article_id: int) -> None:
    """Arama parçaları da gider (doc_chunks ON DELETE CASCADE): ajan bir sonraki aramada makaleyi görmez."""
    article = get_article(s, article_id, lock=True)  # kilit: aynı anda iki silme iki denetim kaydı yazmasın
    if article.source == ArticleSource.CRAWL:
        raise ConflictError("Taranan makale silinemez, sonraki taramada geri gelirdi; yayından kaldırın.")
    audit.record(s, audit.ARTICLE_DELETED, "article", article.id, _snapshot(article))
    s.delete(article)
    s.flush()
