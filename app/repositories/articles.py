from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import ArticleKind, ArticleStatus
from app.models.tables import Article


def list_articles(s: Session, *, status: ArticleStatus | None,
                  kind: ArticleKind | None) -> list[Article]:
    stmt = select(Article).order_by(Article.id)
    if status is not None:
        stmt = stmt.where(Article.status == status)
    if kind is not None:
        stmt = stmt.where(Article.kind == kind)
    return list(s.scalars(stmt))


def get(s: Session, article_id: int, *, lock: bool = False) -> Article | None:
    return s.get(Article, article_id, with_for_update=lock, populate_existing=lock)


def get_by_slug(s: Session, slug: str) -> Article | None:
    return s.scalar(select(Article).where(Article.slug == slug))
