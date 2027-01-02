from fastapi import APIRouter, Depends

from app.api.deps import SessionDep, require
from app.models.enums import ArticleKind, ArticleStatus, Role
from app.schemas.article import ArticleIn, ArticleOut, ArticleUpdate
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


@router.post("", status_code=201, response_model=ApiResponse[ArticleOut], dependencies=[Depends(require(Role.AGENT))])
def create_article(payload: ArticleIn, s: SessionDep):
    return ok(ArticleOut.model_validate(service.create_article(s, payload)))


@router.put("/{article_id}", response_model=ApiResponse[ArticleOut], dependencies=[Depends(require(Role.AGENT))])
def update_article(article_id: int, payload: ArticleUpdate, s: SessionDep):
    return ok(ArticleOut.model_validate(service.update_article(s, article_id, payload, seen=payload.seen_updated_at)))


@router.delete("/{article_id}", response_model=ApiResponse[None], dependencies=[Depends(require(Role.APPROVER))])
def delete_article(article_id: int, s: SessionDep):
    service.delete_article(s, article_id)
    return ok(None)
