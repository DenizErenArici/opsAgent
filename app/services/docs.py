"""Yardım merkezi indeksi (RAG): makaleleri parçalar, vektörlerini doc_chunks'a yazar, arar.

Parça = paragraf. Makalelerimizde her paragraf kendi başına bir kural taşıyor ve
case'in kaynak biçimi "[Kaynak: İade Politikası §2]" paragraf numarasına oturuyor.
Embedding'e başlık da eklenir: "iade" kelimesi geçmeyen paragraf konusunu kaybetmesin.
"""
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.enums import ArticleStatus
from app.models.tables import Article, DocChunk
from app.rag.embedder import get_embedder

MIN_CHARS = 200  # bundan kısa paragraf tek başına anlam taşımıyor, sonrakiyle birleşir
MAX_CHARS = 1200  # bundan uzunsa bölünür (modele giden metin kısa kalsın)
TOP_K = 5


def split(body: str) -> list[str]:
    chunks: list[str] = []
    buffer = ""
    for para in (p.strip() for p in body.split("\n\n")):
        if not para:
            continue
        buffer = f"{buffer}\n\n{para}" if buffer else para
        if len(buffer) >= MIN_CHARS:
            chunks.extend(buffer[i:i + MAX_CHARS] for i in range(0, len(buffer), MAX_CHARS))
            buffer = ""
    if buffer:
        if chunks and len(chunks[-1]) + len(buffer) < MAX_CHARS:
            chunks[-1] = f"{chunks[-1]}\n\n{buffer}"  # sondaki kısa parça öncekine eklenir
        else:
            chunks.append(buffer)
    return chunks


def reindex_article(s: Session, article: Article) -> int:
    """Sadece bu makalenin parçalarını yeniler. Yayında değilse parçaları silinir (ajan görmez)."""
    s.execute(delete(DocChunk).where(DocChunk.article_id == article.id))
    if article.status != ArticleStatus.PUBLISHED:
        return 0
    parts = split(article.body)
    vectors = get_embedder().embed_documents([f"{article.title}\n\n{p}" for p in parts])
    s.add_all(DocChunk(article_id=article.id, chunk_no=i, content=p, embedding=v)
              for i, (p, v) in enumerate(zip(parts, vectors), start=1))
    s.flush()
    return len(parts)


def reindex_all(s: Session) -> int:
    return sum(reindex_article(s, a) for a in s.scalars(select(Article).order_by(Article.id)))


def search(s: Session, query: str, k: int = TOP_K) -> list[dict]:
    embedder = get_embedder()
    q = embedder.embed_query(query)
    distance = DocChunk.embedding.cosine_distance(q)
    rows = s.execute(
        select(DocChunk, Article, (1 - distance).label("score"))
        .join(Article, Article.id == DocChunk.article_id)
        .where(Article.status == ArticleStatus.PUBLISHED)  # indeks zaten öyle; çift güvence
        .order_by(distance).limit(k)
    ).all()
    return [{"ref": f"{a.title} §{c.chunk_no}", "slug": a.slug, "content": c.content,
             "score": round(float(score), 3)}
            for c, a, score in rows if score >= embedder.min_score]
