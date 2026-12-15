"""Faz D arama eval'i: metrikler, altın setin geçerliliği, baseline kapısı."""
import pytest

from eval import search_eval as se
from seed.articles import build_articles


def test_gold_labels_exist_and_are_published():
    published = {r["slug"] for r in build_articles()[0] if r["status"] == "PUBLISHED"}
    gold = se.load_gold()
    assert len({q["id"] for q in gold}) == len(gold)
    missing = {s for q in gold for s in q["relevant"]} - published
    assert not missing, f"korpusta olmayan etiket: {missing}"
    assert sum(1 for q in gold if not q["relevant"]) >= 10


def test_ranked_slugs_dedupes_keep_order():
    assert se.ranked_slugs([{"slug": "a"}, {"slug": "b"}, {"slug": "a"}]) == ["a", "b"]


def test_metrics_for_one_question():
    m = se.score(["x", "iade", "y"], {"iade", "mukerrer"}, k=5)
    assert m["hit@k"] == 1 and m["recall@k"] == 0.5 and m["mrr"] == 0.5
    assert m["precision@k"] == pytest.approx(1 / 5)
    # NDCG: tek isabet 2. sırada; ideal = iki isabet 1. ve 2. sırada.
    assert m["ndcg@k"] == pytest.approx((1 / 1.585) / (1 + 1 / 1.585), rel=1e-3)
    assert se.score([], {"iade"}, k=5)["mrr"] == 0


def test_summary_separates_answerable_and_refusal():
    rows = [{"relevant": ["a"], "ranked": ["a"]},
            {"relevant": ["a"], "ranked": []},  # cevaplanabilirken boş: yanlış ret
            {"relevant": [], "ranked": []},  # doğru ret
            {"relevant": [], "ranked": ["z"]}]  # ret etmesi gerekirken sonuç verdi
    s = se.summarize(rows, k=5)
    assert s["hit@k"] == 0.5 and s["refusal_accuracy"] == 0.5 and s["false_refusal_rate"] == 0.5


BASE = {"embedder": "qwen3-embedding:0.6b", "reranker": None, "k": 5, "corpus_chunks": 38, "metrics": {"mrr": 0.80, "hit@k": 0.90}}


def test_gate_passes_within_tolerance_and_fails_on_drop():
    ok = {**BASE, "metrics": {"mrr": 0.79, "hit@k": 0.95}}
    assert se.gate(ok, BASE) == []
    bad = {**BASE, "metrics": {"mrr": 0.70, "hit@k": 0.95}}
    assert "mrr" in se.gate(bad, BASE)[0]


def test_gate_fails_when_metric_missing():
    assert se.gate({**BASE, "metrics": {"mrr": 0.9}}, BASE)  # karşılaştırılacak metrik yoksa geçme


def test_gate_refuses_different_embedder_or_k():
    with pytest.raises(ValueError):
        se.gate({**BASE, "embedder": "fake"}, BASE)
    with pytest.raises(ValueError):
        se.gate({**BASE, "k": 10}, BASE)
    with pytest.raises(ValueError):  # büyük profil korpusu küçük profilin baseline'ıyla kıyaslanmaz
        se.gate({**BASE, "corpus_chunks": 4000}, BASE)


def test_gate_refuses_different_reranker():
    with pytest.raises(ValueError):
        se.gate({**BASE, "reranker": "qwen3:8b"}, {**BASE, "reranker": None})


def test_gate_refuses_different_answerable_min():
    with pytest.raises(ValueError):
        se.gate({**BASE, "answerable_min": 0.3}, BASE)  # eski baseline: alan yok = kapı kapalı
    assert se.gate({**BASE, "answerable_min": None}, BASE) == []


def test_sweep_applies_threshold_to_top_rerank():
    rows = [{"relevant": ["a"], "ranked": ["a"], "top_rerank": 0.8},
            {"relevant": ["b"], "ranked": ["b"], "top_rerank": 0.3},
            {"relevant": [], "ranked": ["z"], "top_rerank": 0.2},
            {"relevant": [], "ranked": [], "top_rerank": None}]
    by_t = {r["threshold"]: r for r in se.sweep(rows, k=5)}
    assert by_t[0.25]["refusal_accuracy"] == 1.0 and by_t[0.25]["false_refusal_rate"] == 0.0
    assert by_t[0.5]["false_refusal_rate"] == 0.5 and by_t[0.5]["hit@k"] == 0.5
    assert by_t[0.1]["refusal_accuracy"] == 0.5
