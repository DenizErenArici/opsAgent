"""Tekrar talep eşiği ölçümü (Aşama 5b, spec §6.4).

python -m eval.dedupe_eval [--embedder ollama|fake]

eval/data/duplicate_pairs.json: aynı talebin farklı sözlerle yazılmış hali (same=true) ve aynı alanda
farklı istek (same=false, bilerek zor: 'iki fatura' / 'karttan iki çekim'). Her eşik için kesinlik
(birleştirdiklerimizin gerçekten aynı olanı) ve duyarlılık basılır; önerilen eşik = kesinlik >= 0,95
olan en düşük eşik (yanlış birleştirme müşterinin ayrı sorununu kaybettirir).
"""
import argparse
import json
import os
from pathlib import Path

PAIRS = Path(__file__).parent / "data" / "duplicate_pairs.json"
TARGET = 0.95


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--embedder", choices=["ollama", "fake"], default="ollama")
    args = ap.parse_args()
    os.environ["EMBEDDER"] = args.embedder
    from app.rag.embedder import get_embedder
    from app.services.dedupe import cosine

    pairs = json.loads(PAIRS.read_text(encoding="utf-8"))
    emb = get_embedder()
    vecs = emb.embed_documents([p["a"] for p in pairs] + [p["b"] for p in pairs])
    n = len(pairs)
    scored = [(cosine(vecs[i], vecs[n + i]), p["same"]) for i, p in enumerate(pairs)]
    same = [s for s, y in scored if y]
    diff = [s for s, y in scored if not y]
    print(f"model={emb.name} çift={n} aynı={len(same)} farklı={len(diff)}")
    print(f"aynı: min {min(same):.3f} medyan {sorted(same)[len(same) // 2]:.3f} | "
          f"farklı: medyan {sorted(diff)[len(diff) // 2]:.3f} max {max(diff):.3f}")
    print("eşik   kesinlik  duyarlılık  birleşen")
    best = None
    for t in [x / 100 for x in range(60, 100)]:
        tp = sum(1 for s, y in scored if s >= t and y)
        fp = sum(1 for s, y in scored if s >= t and not y)
        if tp + fp == 0:
            continue
        precision, recall = tp / (tp + fp), tp / len(same)
        print(f"{t:.2f}   {precision:.3f}     {recall:.3f}       {tp + fp}")
        if best is None and precision >= TARGET:
            best = (t, precision, recall)
    if best:
        print(f"önerilen eşik {best[0]:.2f} (kesinlik {best[1]:.3f}, duyarlılık {best[2]:.3f})")
    else:
        print("hiçbir eşik kesinlik hedefini tutmadı")


if __name__ == "__main__":
    main()
