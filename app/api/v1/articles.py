from fastapi import APIRouter

from app.api.deps import SessionDep
from app.models.enums import ArticleKind, ArticleStatus
from app.schemas.article import ArticleIn, ArticleOut
from app.schemas.common import ApiResponse, ok
from app.services import articles as service

router = APIRouter(prefix="/articles", tags=["articles"])


@router.get("", response_model=ApiResponse[list[ArticleOut]])
def list_articles(s: SessionDep, status: ArticleStatus | None = None,
                  kind: ArticleKind | None = None):
    return ok([ArticleOut.model_validate(a)
               for a in service.list_articles(s, status=status, kind=kind)])


@router.get("/{article_id}", response_model=ApiResponse[ArticleOut])
def get_article(article_id: int, s: SessionDep):
    return ok(ArticleOut.model_validate(service.get_article(s, article_id)))


@router.post("", status_code=201, response_model=ApiResponse[ArticleOut])
def create_article(payload: ArticleIn, s: SessionDep):
    return ok(ArticleOut.model_validate(service.create_article(s, payload)))


@router.put("/{article_id}", response_model=ApiResponse[ArticleOut])
def update_article(article_id: int, payload: ArticleIn, s: SessionDep):
    return ok(ArticleOut.model_validate(service.update_article(s, article_id, payload)))
