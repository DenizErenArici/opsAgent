from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ArticleKind, ArticleSource, ArticleStatus


class ArticleIn(BaseModel):
    # Slug kaynak gösterirken kullanılır (case §3.5): URL'de güvenli, küçük harf.
    slug: str = Field(pattern=r"^[a-z0-9-]{3,100}$")
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1)
    kind: ArticleKind
    status: ArticleStatus


class ArticleUpdate(ArticleIn):
    # Editör açıldığında makalenin updated_at değeri: bu arada değişen makale eski sayfadan ezilmesin.
    seen_updated_at: datetime | None = None


class ArticleOut(ArticleIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    updated_at: datetime
    source: ArticleSource  # CRAWL: yardım merkezinden tarandı, düzenlenemez
    source_url: str | None
