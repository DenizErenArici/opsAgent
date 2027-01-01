"""Yardım merkezi indeksi (RAG): makaleleri parçalar, vektörlerini doc_chunks'a yazar, arar.

Parça = paragraf. Makalelerimizde her paragraf kendi başına bir kural taşıyor ve
case'in kaynak biçimi "[Kaynak: İade Politikası §2]" paragraf numarasına oturuyor.
Embedding'e başlık da eklenir: "iade" kelimesi geçmeyen paragraf konusunu kaybetmesin.

Hibrit arama (Faz D): vektör (anlam) + Postgres tam metin (kelime: "ERR-2210", "403", "GİB"),
iki sıralama RRF ile birleşir; reranker açıksa ilk 10 aday model ile yeniden sıralanır.
Kararlar ve ölçüm: docs/interview/DECISIONS.md #25-#27.
"""
import hashlib
import logging

import httpx
from sqlalchemy import Text, delete, func, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session

from app.core import config
from app.core.errors import AppError
from app.models.enums import ArticleStatus
from app.models.tables import Article, DocChunk
from app.rag.embedder import get_embedder
from app.rag.reranker import get_reranker

logger = logging.getLogger("opsagent.rag")

MIN_CHARS = 200  # bundan kısa paragraf tek başına anlam taşımıyor, sonrakiyle birleşir
MAX_CHARS = 1200  # bundan uzunsa bölünür (modele giden metin kısa kalsın)
TOP_K = 5
FTS_CONFIG = "turkish"  # Postgres'in Türkçe kök bulucusu: "faturalarımı" -> "fatura"
CANDIDATES = 20  # her ayaktan RRF'e giren aday sayısı
RRF_K = 60  # RRF sabiti (literatürdeki varsayılan): üst sıralar arasındaki farkı yumuşatır
RERANK_POOL = 10  # reranker'a giden aday sayısı: her aday bir model çağrısı (~0.1 sn)


# Aynı kuralı panel de çizer (makale düzenlemede §n): frontend/src/pages/ArticleEdit.tsx::sections.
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
    texts = [f"{article.title}\n\n{p}" for p in parts]
    embedder = get_embedder()
    vectors = embedder.embed_documents(texts)
    digest = source_md5(article)
    s.add_all(DocChunk(article_id=article.id, chunk_no=i, content=p, embedding=v,
                       tsv=func.to_tsvector(FTS_CONFIG, text), embedder=embedder.name,
                       source_md5=digest)
              for i, (p, text, v) in enumerate(zip(parts, texts, vectors), start=1))
    s.flush()
    return len(parts)


def source_md5(article: Article) -> str:
    """Makale metninin özeti. Migration f5a6b7c8d9e0'daki SQL md5(title || '\\n\\n' || body) ile aynı."""
    return hashlib.md5(f"{article.title}\n\n{article.body}".encode()).hexdigest()


def reindex_all(s: Session) -> int:
    return sum(reindex_article(s, a) for a in s.scalars(select(Article).order_by(Article.id)))


def or_query(query: str):
    """Sorgu kelimelerini VEYA ile bağlar. plainto_tsquery VE kullanır: müşterinin cümlesindeki
    her kelime ("istiyoruz", "programı") aynı paragrafta geçmez, VE ile neredeyse hiç sonuç çıkmaz.
    Sıralama ts_rank_cd ile: çok kelime eşleşen parça öne geçer."""
    return func.replace(func.plainto_tsquery(FTS_CONFIG, query).cast(Text), "&", "|").cast(TSQUERY)


def _rrf(*rankings: list[int]) -> list[int]:
    """Reciprocal Rank Fusion: her listede r. sıradaki aday 1/(RRF_K + r) puan alır, puanlar toplanır.
    Skorlar değil sıralar birleşir: kosinüs (0-1) ile ts_rank (sınırsız) aynı ölçekte değil."""
    score: dict[int, float] = {}
    for ranking in rankings:
        for r, cid in enumerate(ranking, start=1):
            score[cid] = score.get(cid, 0) + 1 / (RRF_K + r)
    return sorted(score, key=lambda c: -score[c])


class IndexMismatchError(AppError):
    code = "INDEX_MISMATCH"
    status = 409


def search(s: Session, query: str, k: int = TOP_K, *, rerank: bool = True) -> list[dict]:
    """rerank=False: widget önerisi (yazarken, hızlı olmalı); reranker ve cevaplanabilirlik kapısı atlanır."""
    embedder = get_embedder()
    # Farklı modelin vektörüyle kosinüs sayı üretir ama anlamsızdır: sessiz yanlış yerine hata.
    other = s.scalar(select(DocChunk.embedder).where(DocChunk.embedder != embedder.name).limit(1))
    if other:
        raise IndexMismatchError(
            f"Doküman indeksi '{other}' ile kurulmuş, sorgu '{embedder.name}' ile yapılıyor. "
            "Arama yapılamadı; makaleler yeniden indekslenmeli (python -m seed ya da reindex).")
    distance = DocChunk.embedding.cosine_distance(embedder.embed_query(query))
    published = Article.status == ArticleStatus.PUBLISHED  # indeks zaten öyle; çift güvence
    vec = s.execute(select(DocChunk.id, (1 - distance).label("sim")).join(Article)
                    .where(published).order_by(distance).limit(CANDIDATES)).all()
    # Tam metin sıralaması ts_rank_cd (kelimelerin birbirine yakınlığı). BM25 denendi, müşteri
    # cümlelerindeki nadir ama ilgisiz kelimeleri ("telefonla") ödüllendirdi: DECISIONS #26.
    tsq = or_query(query)
    fts = s.scalars(select(DocChunk.id).join(Article)
                    .where(published, DocChunk.tsv.op("@@")(tsq))
                    .order_by(func.ts_rank_cd(DocChunk.tsv, tsq).desc(), DocChunk.id)
                    .limit(CANDIDATES)).all()
    sim = {cid: float(v) for cid, v in vec}
    # Aday ya vektör eşiğini geçer ya da kelimesi eşleşir. Sadece vektör eşiği uygulanınca tam
    # metnin bulduğu (ERR-2210, 403) parçalar eleniyordu, hit@5 baseline'ın altına düştü (DECISIONS #25).
    matched = set(fts)
    reranker = get_reranker() if rerank else None
    pool = max(k, RERANK_POOL) if reranker else k
    ids = [c for c in _rrf([c for c, _ in vec], fts)
           if sim.get(c, 0) >= embedder.min_score or c in matched][:pool]
    rows = {c.id: (c, a) for c, a in s.execute(
        select(DocChunk, Article).join(Article).where(DocChunk.id.in_(ids)))}
    results, stale_seen = [], set()
    for i in ids:
        if i not in rows:
            # Bu arada worker makaleyi yeniden indeksledi (parça silindi): atla, güncel hali sonraki
            # aramada gelir. Her sorgu en son commit'i görür (READ COMMITTED). Denetim 16 Aralık.
            continue
        c, a = rows[i]
        result = {"ref": f"{a.title} §{c.chunk_no}", "slug": a.slug, "kind": a.kind, "content": c.content,
                  "score": round(sim[i], 3) if i in sim else None,  # None: sadece kelimeyle geldi
                  "rerank": None, "stale": False}
        if c.source_md5 != source_md5(a):
            # Makale indekslendikten sonra değişti, yeniden indeksleme kuyrukta: eski parça
            # yanlış bilgi verir (iade süresi değişti ama ajan eskisini kaynaklı yazar).
            # Güncel metnin tamamı bir kez verilir; § yok çünkü paragraf numaraları kaymış olabilir.
            if a.id in stale_seen:
                continue
            stale_seen.add(a.id)
            result.update(ref=a.title, content=a.body, stale=True)
        results.append(result)
    if reranker and results:
        results = _rerank(reranker, query, results)
        # Cevaplanabilirlik kapısı: en iyi aday bile "soruyu cevaplıyor" puanı almadıysa sonuç yok;
        # ajan "dokümanlarda bulamadım" der. Reranker düştüyse (puan None) kapı uygulanmaz.
        minimum = config.ANSWERABLE_MIN
        if minimum is not None and results[0]["rerank"] is not None \
                and max(r["rerank"] for r in results) < minimum:
            return []
    return results[:k]


def _rerank(reranker, query: str, results: list[dict]) -> list[dict]:
    """Model puanına göre sıralar. Model erişilemezse hibrit sıra kalır: arama düşmez, sadece
    sıralama kalitesi azalır (embedding de Ollama'da; o da kapalıysa search zaten hata verir)."""
    try:
        scores = reranker.score(query, [f"{r['ref']}\n{r['content']}" for r in results])
    # Ağ hatası ya da beklenmeyen cevap biçimi (eski Ollama logprobs döndürmez -> KeyError):
    # ikisinde de arama düşmez, sadece yeniden sıralama atlanır.
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        logger.warning("reranker (%s) kullanılamadı, hibrit sıra kullanıldı", reranker.name, exc_info=True)
        return results
    order = sorted(range(len(results)), key=lambda i: -scores[i])  # sorted kararlı: eşitlikte hibrit sıra
    return [{**results[i], "rerank": round(float(scores[i]), 4)} for i in order]
