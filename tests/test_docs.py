"""RAG: parçalama, indeks (yalnız yayındakiler), arama, kaynak biçimi, 'bulamadım'.

Testler sahte embedder kullanır (conftest: EMBEDDER=fake); gerçek model yüklenmez.
Sahte embedder anlam bilmez, kelime eşleştirir: burada sorgular altyapıyı (indeks, filtre,
eşik, kaynak biçimi) sınar. Anlamsal kalite gerçek modelle ayrıca ölçülür.
"""
import pytest
from sqlalchemy import String, func, select

from app.agent.tools import build_tools
from app.rag.decompose import split_questions
from app.models.enums import ArticleStatus
from app.models.tables import Article, DocChunk
from app.schemas.article import ArticleIn
from app.services import articles as articles_service
from app.services import docs


@pytest.fixture
def db(db):
    # İndeks sadece burada kurulur: her testte 35 makaleyi vektörlemek paketi yavaşlatıyordu.
    docs.reindex_all(db)
    return db


def test_split_paragraphs_merges_short_ones():
    body = "Kısa giriş.\n\n" + "Uzun paragraf. " * 30 + "\n\nİkinci uzun. " + "x " * 150
    chunks = docs.split(body)
    assert len(chunks) == 2
    assert chunks[0].startswith("Kısa giriş.")  # kısa olan sonrakiyle birleşti
    assert all(len(c) <= docs.MAX_CHARS for c in chunks)


def test_only_published_articles_indexed(db):
    indexed = set(db.scalars(select(DocChunk.article_id).distinct()))
    published = set(db.scalars(select(Article.id).where(Article.status == ArticleStatus.PUBLISHED)))
    assert indexed == published


def test_search_finds_refund_policy_with_ref(db):
    results = docs.search(db, "İade Politikası iade talep")
    assert results and results[0]["slug"] == "iade-politikasi"
    assert results[0]["ref"].startswith("İade Politikası §")
    assert "14 gün" in " ".join(r["content"] for r in results)


def test_search_not_found_returns_empty(db):
    assert docs.search(db, "Mars uzay teleskobu") == []


def test_update_reindexes_only_that_article(db, drain):
    other_ids = set(db.scalars(select(DocChunk.id).where(DocChunk.article_id != 1)))
    a = db.get(Article, 1)
    data = ArticleIn(slug=a.slug, title=a.title, kind=a.kind, status=a.status,
                     body="Uzay seyahati politikası: iade yapılmaz. " * 10)
    articles_service.update_article(db, 1, data)
    drain()  # indeksleme kuyrukta
    assert set(db.scalars(select(DocChunk.id).where(DocChunk.article_id != 1))) == other_ids
    texts = db.scalars(select(DocChunk.content).where(DocChunk.article_id == 1)).all()
    assert texts and all("Uzay" in t for t in texts)


def test_unpublish_removes_chunks(db, drain):
    a = db.get(Article, 1)
    data = ArticleIn(slug=a.slug, title=a.title, kind=a.kind, body=a.body,
                     status=ArticleStatus.DRAFT)
    articles_service.update_article(db, 1, data)
    drain()
    count = db.scalar(select(func.count()).select_from(DocChunk).where(DocChunk.article_id == 1))
    assert count == 0


def test_search_docs_tool(db):
    tools = build_tools(db)
    out = tools["search_docs"]["fn"](query="İade Politikası iade talep")
    assert out["results"][0]["ref"].startswith("İade Politikası")
    out = tools["search_docs"]["fn"](query="Mars uzay teleskobu")
    assert out["results"] == [] and "bulamadım" in out["note"]


def test_search_docs_adds_sub_questions_of_task(db):
    """Çok istekli talep: görevdeki her alt soru ayrıca aranır, sonuçlar modelin sorgusununkilere eklenir
    (modelin sorgusu yine 5 sonuç); aynı parça iki kez gelmez."""
    task = "İade Politikası iade talep nasıl yapılır? Ayrıca Abonelik Ödeme Yöntemleri havale kabul ediliyor mu?"
    alone = build_tools(db)["search_docs"]["fn"](query="iade talep")
    out = build_tools(db, questions=split_questions(task))["search_docs"]["fn"](query="iade talep")
    refs = [r["ref"] for r in out["results"]]
    assert refs[:len(alone["results"])] == [r["ref"] for r in alone["results"]]  # modelin sonuçları önde, aynen
    assert any(r.startswith("Abonelik Ödeme Yöntemleri") for r in refs) and len(refs) == len(set(refs))
    assert not any("query" in r for r in out["results"])  # D1'de alan modeli kaynaksız cevaba itti (DECISIONS #62)


def test_search_docs_single_task_unchanged(db):
    task = "İade Politikası iade talep nasıl yapılır?"
    alone = build_tools(db)["search_docs"]["fn"](query="iade talep")["results"]
    out = build_tools(db, questions=split_questions(task))["search_docs"]["fn"](query="iade talep")["results"]
    assert [r["ref"] for r in out] == [r["ref"] for r in alone]


def test_search_docs_uses_fetched_ticket_customer_text(db):
    """Widget run'ında görev sadece 'Talep #N için taslak' der: müşteri metni get_ticket'tan gelir."""
    from app.models.enums import MessageKind
    from app.models.tables import TicketMessage
    db.add(TicketMessage(ticket_id=1, kind=MessageKind.CUSTOMER, author="Müşteri",
                         body="İade Politikası iade talep nasıl yapılır? Bir de Abonelik Ödeme Yöntemleri havale var mı?"))
    db.flush()
    tools = build_tools(db)  # görev tek istek: alt soru yok
    tools["get_ticket"]["fn"](ticket_id=1)
    refs = [r["ref"] for r in tools["search_docs"]["fn"](query="iade talep")["results"]]
    assert any(r.startswith("Abonelik Ödeme Yöntemleri") for r in refs)


def test_draft_articles_never_returned(db):
    drafts = db.scalars(select(Article.slug).where(Article.status == ArticleStatus.DRAFT)).all()
    for slug in drafts:
        assert all(r["slug"] not in drafts for r in docs.search(db, slug.replace("-", " ")))


def test_article_save_does_not_wait_for_embedder(db, monkeypatch):
    # H8: embedding modeli çökse bile editör makaleyi kaydedebilmeli; indeksleme kuyrukta.
    from app.rag import embedder

    class Broken:
        def embed_documents(self, texts):
            raise RuntimeError("model yüklenemedi")

    monkeypatch.setattr(embedder, "get_embedder", lambda: Broken())
    monkeypatch.setattr(docs, "get_embedder", lambda: Broken())
    a = db.get(Article, 2)
    data = ArticleIn(slug=a.slug, title="Yeni başlık", body=a.body, kind=a.kind, status=a.status)
    assert articles_service.update_article(db, 2, data).title == "Yeni başlık"


def test_search_unavailable_is_not_not_found(db, monkeypatch):
    # Embedding servisi (Ollama) kapalıyken ajan "dokümanlarda bulamadım" dememeli: doküman var,
    # arama yapılamadı. Temsilci "böyle bir politika yok" sanmasın.
    import httpx

    def down(*a, **k):
        raise httpx.ConnectError("bağlantı reddedildi")

    monkeypatch.setattr(docs, "search", down)
    out = build_tools(db)["search_docs"]["fn"](query="iade süresi")
    assert "kullanılamıyor" in out["error"] and "bulamadım" not in out["error"].lower().replace("'bulamadım' deme", "")


def test_scenario_reports_search_outage(client, db, drain, monkeypatch):
    import httpx

    monkeypatch.setattr(docs, "search", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("x")))
    r = client.post("/api/v1/agent/runs", json={"question": "iade süresi kaç gün"})
    drain()
    answer = client.get(f"/api/v1/agent/runs/{r.json()['data']['id']}").json()["data"]["answer"]
    assert "kullanılamıyor" in answer and "bulamadım" not in answer.lower()


# ---------- Hibrit arama (Faz D) ----------

def test_chunks_get_fulltext_vector_with_title(db):
    tsv = db.scalar(select(DocChunk.tsv.cast(String)).join(Article)
                    .where(Article.slug == "api-erisimi"))
    assert "'api':1" in tsv  # 1. pozisyon başlık ("API Erişimi"): başlık da indekste


def test_exact_term_found_by_fulltext(db):
    # Sahte embedder'da bu parçanın benzerliği eşiğin altında: sadece vektörle hiç gelmiyordu.
    # İlk sırayı iddia etmiyoruz: ts_rank'te IDF yok, "ERR-500" geçen makale 'err' ile öne çıkıyor.
    results = docs.search(db, "ERR-2210 hatası")
    hit = next(r for r in results if r["slug"] == "e-fatura-gonderim-hatalari")
    assert hit["score"] is None or hit["score"] < 0.15  # vektör eşiğini geçmedi, kelimeyle geldi


def test_or_query_matches_any_word(db):
    q = db.scalar(select(docs.or_query("mali mühür nereye tanımlanır").cast(String)))
    assert "|" in q and "&" not in q



# ---------- İndeks bütünlüğü: embedder adı + bayat kaynak (Faz D kapanışı) ----------

def test_chunks_record_embedder_and_source_hash(db):
    c = db.scalars(select(DocChunk).where(DocChunk.article_id == 1)).first()
    a = db.get(Article, 1)
    assert c.embedder == "fake"
    assert c.source_md5 == docs.source_md5(a)


def test_search_refuses_index_built_by_other_embedder(db):
    from app.core.errors import AppError
    db.execute(DocChunk.__table__.update().values(embedder="baska-model"))
    with pytest.raises(AppError, match="baska-model"):
        docs.search(db, "iade süresi")
    out = build_tools(db)["search_docs"]["fn"](query="iade süresi")
    assert "yeniden indeks" in out["error"]


def test_stale_chunk_serves_current_article_text(db, drain):
    a = db.scalar(select(Article).where(Article.slug == "iade-politikasi"))
    new_body = a.body.replace("14 gün", "30 gün")
    assert new_body != a.body
    articles_service.update_article(db, a.id, ArticleIn(
        slug=a.slug, title=a.title, kind=a.kind, status=a.status, body=new_body))
    # Worker henüz çalışmadı: indekste eski "14 gün" parçaları duruyor.
    hits = [r for r in docs.search(db, "İade Politikası iade talep") if r["slug"] == "iade-politikasi"]
    assert hits and all(r["stale"] and "30 gün" in r["content"] and "14 gün" not in r["content"]
                        for r in hits)
    drain()
    hits = [r for r in docs.search(db, "İade Politikası iade talep") if r["slug"] == "iade-politikasi"]
    assert hits and not any(r["stale"] for r in hits)


def test_search_docs_tool_marks_stale_results(db):
    a = db.scalar(select(Article).where(Article.slug == "iade-politikasi"))
    a.body = a.body.replace("14 gün", "30 gün")
    db.flush()
    out = build_tools(db)["search_docs"]["fn"](query="İade Politikası iade talep")
    stale = [r for r in out["results"] if r.get("stale")]
    assert stale and "güncel" in out["note"]


def test_small_tenant_vector_search_not_empty(db):  # 1c Review Focus 5
    """Kiracı filtresiyle arama, büyük kiracının parçaları arasında küçük kiracıyı boş döndürmemeli
    (HNSW + filtre tuzağı; ölçekteki davranış loadtest.explain raporunda)."""
    from app.core.tenancy import set_tenant
    set_tenant(db, 2)
    docs.reindex_all(db)
    results = docs.search(db, "randevu iptal ön ödeme")
    own = set(db.scalars(select(Article.slug)))
    set_tenant(db, 1)
    assert results and {r["slug"] for r in results} <= own  # sadece Rezervix makaleleri
    # Vektör ayağı da sonuç getirmeli (tam metin tek başına testi geçirmesin): score yalnız vektör adayında dolu.
    assert any(r["score"] is not None for r in results)


def test_integrity_check_has_tenant_index(db):
    # 1c ölçümü: her aramadaki embedder kontrolü 1.000 kiracıda tüm doc_chunks'ı tarıyordu (25 ms).
    from sqlalchemy import text
    defs = db.scalars(text("SELECT indexdef FROM pg_indexes WHERE indexname='ix_doc_chunks_tenant_embedder'")).all()
    assert defs and "(tenant_id, embedder)" in defs[0]
