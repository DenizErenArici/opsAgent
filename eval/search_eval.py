"""Arama kalitesi eval'i (Faz D): altın setteki her soruyu ajanın kullandığı aramadan geçirir.

Çalıştırma (Ollama + dolu DB gerekir):
    python -m eval.search_eval                  # ölç, eval/reports/ altına yaz
    python -m eval.search_eval --save-baseline  # sonucu eval/baseline.json yap
    python -m eval.search_eval --check          # baseline'dan kötüyse çıkış kodu 1 (kapı)

Metrikler makale düzeyinde (parçalar slug'a indirilir, ilk görülen sıra korunur):
- hit@k: doğru makalelerden en az biri ilk k sonuçta mı (ajan için en anlamlı sayı)
- recall@k: doğru makalelerin kaçta kaçı ilk k'da
- precision@k: ilk k'nın kaçta kaçı doğru (çoğu soruda tek doğru makale var: tavanı düşük)
- mrr: ilk doğru sonucun sırasının tersi (1. sıra = 1, 2. = 0.5)
- ndcg@k: sıralama kalitesi, üst sıradaki isabet daha değerli
- refusal_accuracy: cevapsız sorularda boş sonuç oranı (eşik altı = "bulamadım")
- false_refusal_rate: cevaplanabilir sorularda boş sonuç oranı
"""
import argparse
import json
import math
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GOLD = ROOT / "data" / "search_gold.json"
BASELINE = ROOT / "baseline.json"
REPORTS = ROOT / "reports"
TOLERANCE = 0.02  # ölçüm tekrarında küçük oynamalar kapıyı düşürmesin
HIGHER_IS_BETTER = ("hit@k", "recall@k", "precision@k", "mrr", "ndcg@k", "refusal_accuracy")
LOWER_IS_BETTER = ("false_refusal_rate",)


def load_gold() -> list[dict]:
    return json.loads(GOLD.read_text(encoding="utf-8"))["questions"]


def ranked_slugs(results: list[dict]) -> list[str]:
    return list(dict.fromkeys(r["slug"] for r in results))


def score(ranked: list[str], relevant: set[str], k: int) -> dict:
    top = ranked[:k]
    hits = [1 if s in relevant else 0 for s in top]
    first = next((i for i, h in enumerate(hits) if h), None)
    dcg = sum(h / math.log2(i + 2) for i, h in enumerate(hits))
    ideal = sum(1 / math.log2(i + 2) for i in range(min(len(relevant), k)))
    return {"hit@k": int(any(hits)), "recall@k": sum(hits) / len(relevant),
            "precision@k": sum(hits) / k, "mrr": 0 if first is None else 1 / (first + 1),
            "ndcg@k": dcg / ideal}


def summarize(rows: list[dict], k: int) -> dict:
    answerable = [r for r in rows if r["relevant"]]
    unanswerable = [r for r in rows if not r["relevant"]]
    per = [score(r["ranked"], set(r["relevant"]), k) for r in answerable]
    out = {m: round(sum(p[m] for p in per) / len(per), 4) for m in per[0]} if per else {}
    if unanswerable:
        out["refusal_accuracy"] = round(sum(not r["ranked"] for r in unanswerable) / len(unanswerable), 4)
    if answerable:
        out["false_refusal_rate"] = round(sum(not r["ranked"] for r in answerable) / len(answerable), 4)
    return out


def gate(current: dict, baseline: dict) -> list[str]:
    """Baseline'a göre kötüleşen metrikler. Farklı embedder, reranker, k ya da korpus (seed profili)
    ile karşılaştırma anlamsız: hata. (corpus_chunks sadece sayı: aynı boyutlu farklı korpusu ayırmaz.)"""
    for key in ("embedder", "reranker", "k", "corpus_chunks"):
        if current[key] != baseline[key]:
            raise ValueError(f"{key} farklı (şimdi {current[key]}, baseline {baseline[key]}): "
                             "karşılaştırma yapılmaz, yeni baseline kaydet")
    failures = []
    for name, base in baseline["metrics"].items():
        now = current["metrics"].get(name)
        if now is None:
            failures.append(f"{name}: ölçülmedi (karşılaştırılacak metrik yoksa geçmez)")
        elif name in LOWER_IS_BETTER and now > base + TOLERANCE:
            failures.append(f"{name}: {base} -> {now} (arttı)")
        elif name in HIGHER_IS_BETTER and now < base - TOLERANCE:
            failures.append(f"{name}: {base} -> {now} (düştü)")
    return failures


def run(k: int) -> dict:
    from sqlalchemy import func, select

    from app.core.db import SessionLocal
    from app.models.tables import DocChunk
    from app.rag.embedder import get_embedder
    from app.rag.reranker import get_reranker
    from app.services import docs as docs_service

    rows = []
    with SessionLocal() as s:
        chunks = s.scalar(select(func.count()).select_from(DocChunk))
        for q in load_gold():
            ranked = ranked_slugs(docs_service.search(s, q["q"], k=k))
            rows.append({**q, "ranked": ranked})
    reranker = get_reranker()
    return {"embedder": get_embedder().name, "k": k, "corpus_chunks": chunks,
            "reranker": reranker.name if reranker else None,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "metrics": summarize(rows, k), "questions": rows}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("-k", type=int, default=5)
    p.add_argument("--save-baseline", action="store_true")
    p.add_argument("--check", action="store_true")
    a = p.parse_args(argv)

    report = run(a.k)
    REPORTS.mkdir(exist_ok=True)
    path = REPORTS / f"search-{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"embedder": report["embedder"], "reranker": report["reranker"], "k": a.k,
                      **report["metrics"]}, indent=1))
    misses = [f"{r['id']}: {r['q']} -> {r['ranked'][:3]}" for r in report["questions"]
              if r["relevant"] and not set(r["relevant"]) & set(r["ranked"])]
    wrong_answers = [f"{r['id']}: {r['q']} -> {r['ranked'][:3]}" for r in report["questions"]
                     if not r["relevant"] and r["ranked"]]
    print("\nIskalanan (doğru makale ilk k'da yok):", *misses or ["-"], sep="\n  ")
    print("Ret etmedi (cevapsız soruya sonuç döndü):", *wrong_answers or ["-"], sep="\n  ")
    print(f"\nRapor: {path}")

    if a.save_baseline:
        base = {k: report[k] for k in ("embedder", "reranker", "k", "corpus_chunks", "created_at", "metrics")}
        BASELINE.write_text(json.dumps(base, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Baseline kaydedildi: {BASELINE}")
    if a.check:
        failures = gate(report, json.loads(BASELINE.read_text(encoding="utf-8")))
        print("KAPI:", "GEÇTİ" if not failures else "KALDI", *failures, sep="\n  ")
        return 1 if failures else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
