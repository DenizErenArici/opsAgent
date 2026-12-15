"""Kişi adı maskeleme ölçümü (Faz E): elle yazılmış altın sette kesinlik ve duyarlılık.

    python -m eval.names_eval                          # sadece kural katmanı
    NAME_NER_MODEL=qwen3:8b python -m eval.names_eval  # kural + model katmanı
    python -m eval.names_eval --wikiner                # dış set: Turkish-WikiNER test (insan etiketli)

Turkish-WikiNER (CC BY-SA 4.0, turkish-nlp-suite; Wikipedia cümleleri, Co-one etiketledi): bizden
bağımsız etiket, ama alan farklı (ansiklopedi; tarihî ve yabancı adlar, tek soyad "Atatürk").
Git dışında: eval/data/external/turkish_wikiner/test.json (Hugging Face datasets-server JSON'undan).

Eşleşme ad yazılışı düzeyinde (birebir): "Ayşe" beklenirken "Ayşe Yılmaz" bulunursa biri yanlış
pozitif, biri kaçırma sayılır (katı ölçü).
"""
import json
import sys
import time
from pathlib import Path

GOLD = Path(__file__).resolve().parent / "data" / "names_gold.json"
WIKINER = Path(__file__).resolve().parent / "data" / "external" / "turkish_wikiner" / "test.json"


def load_gold() -> list[dict]:
    return json.loads(GOLD.read_text(encoding="utf-8"))["sentences"]


def wikiner_rows(data: dict) -> list[dict]:
    """IOB etiketli token'lardan cümle + beklenen kişi adları (son token'daki kesme ekli kısım atılır)."""
    names_of = data["tag_names"]
    out = []
    for r in data["rows"]:
        found, cur = [], []
        for tok, tag in zip(r["tokens"], [names_of[i] for i in r["tags"]], strict=True):
            if tag == "B-PERSON" or (tag == "I-PERSON" and not cur):
                if cur:
                    found.append(cur)
                cur = [tok]
            elif tag == "I-PERSON":
                cur.append(tok)
            else:
                if cur:
                    found.append(cur)
                cur = []
        if cur:
            found.append(cur)
        names = [" ".join(ws[:-1] + [ws[-1].replace("’", "'").split("'")[0]]) for ws in found]
        out.append({"text": " ".join(r["tokens"]), "names": names})
    return out


def score(rows: list[dict]) -> dict:
    tp = sum(len(set(r["expected"]) & set(r["found"])) for r in rows)
    fp = sum(len(set(r["found"]) - set(r["expected"])) for r in rows)
    fn = sum(len(set(r["expected"]) - set(r["found"])) for r in rows)
    return {"tp": tp, "fp": fp, "fn": fn,
            "precision": round(tp / (tp + fp), 3) if tp + fp else None,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None}


def found_names(text: str, ner) -> list[str]:
    from app.agent.masking import Masker
    m = Masker(ner=ner)
    m.mask(text)
    return [v for k, v in m.to_dict().items() if k.startswith("[AD_")]


def main() -> int:
    from app.agent.names import get_name_finder
    ner = get_name_finder()
    wiki = "--wikiner" in sys.argv
    gold = wikiner_rows(json.loads(WIKINER.read_text(encoding="utf-8"))) if wiki else load_gold()
    rows, t0 = [], time.perf_counter()
    for g in gold:
        rows.append({"text": g["text"], "expected": g["names"], "found": found_names(g["text"], ner)})
    out = {"set": "turkish-wikiNER test" if wiki else "names_gold (elle)",
           "layers": "kural + model (" + ner.name + ")" if ner else "kural", **score(rows),
           "ms_per_sentence": round((time.perf_counter() - t0) * 1000 / len(rows), 1)}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    for r in rows[:40] if not wiki else [r for r in rows if set(r["expected"]) != set(r["found"])][:25]:
        if set(r["expected"]) != set(r["found"]):
            print(f"  beklenen {r['expected']} bulunan {r['found']}: {r['text'][:70]!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
