"""Dosyadan makale: her dosya bir makale (Word, PDF, Markdown, düz metin, HTML; app/rag/file_text.py).

Eşleme başlıktan türeyen slug ile: aynı başlık yeniden yüklenirse makale güncellenir, kopyası açılmaz. Yeni makale
taslaktır, ajan ancak bir insan yayınlayınca okur; var olan makalenin durumu değişmez (yayındaysa metni hemen değişir,
önizleme bunu yazar). Okunamayan dosya ötekileri engellemez: CSV'deki gibi satırlar birbirine bağlı değil.
"""
import hashlib
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.enums import ArticleKind, ArticleSource, ArticleStatus
from app.rag import file_text
from app.repositories import articles as repo
from app.schemas.article import ArticleIn
from app.services import articles
from app.services.crawler import slugify

MAX_FILES = 10
EXCERPT = 280


@dataclass
class FileResult:
    name: str
    outcome: str  # created | updated | unchanged | error
    title: str = ""
    paragraphs: int = 0
    excerpt: str = ""  # metin düzgün okunmuş mu, insan buradan görür
    published: bool = False  # updated: yayındaki makalenin metni değişiyor
    article_id: int | None = None
    message: str = ""


def _slug(title: str) -> str:
    slug = slugify(title)
    # Latin harfi olmayan başlık: aynı başlık hep aynı slug'ı versin (yeniden yükleme eşleşsin).
    return slug if len(slug) >= 3 else f"belge-{hashlib.sha256(title.encode()).hexdigest()[:10]}"


def import_files(s: Session, files: list[tuple[str, bytes]], *, dry_run: bool) -> list[FileResult]:
    out: list[FileResult] = []
    seen: dict[str, str] = {}
    for name, data in files:
        name = name[:200]
        try:
            title, body = file_text.read(name, data)
        except file_text.FileTextError as e:
            out.append(FileResult(name, "error", message=e.message))
            continue
        r = FileResult(name, "created", title, len(body.split("\n\n")), body[:EXCERPT])
        out.append(r)
        slug = _slug(title)
        if slug in seen:
            r.outcome, r.message = "error", f"{seen[slug]} dosyasıyla aynı başlık; birinin başlığını değiştirin."
            continue
        seen[slug] = name
        old = repo.get_by_slug(s, slug)
        if old is not None and old.source == ArticleSource.CRAWL:
            r.outcome, r.message = "error", "Aynı başlıklı makale yardım sitenizden taranıyor; dosyayla değiştirilemez."
            continue
        if old is not None:
            r.article_id, r.published = old.id, old.status == ArticleStatus.PUBLISHED
            same = (old.title, old.body.replace("\r\n", "\n").strip()) == (title, body)
            r.outcome = "unchanged" if same else "updated"
        if dry_run or r.outcome == "unchanged":
            continue
        if old is None:
            r.article_id = articles.create_article(s, ArticleIn(
                slug=slug, title=title, body=body, kind=ArticleKind.HELP, status=ArticleStatus.DRAFT)).id
        else:
            articles.update_article(s, old.id, ArticleIn(
                slug=slug, title=title, body=body, kind=old.kind, status=old.status))
    return out
