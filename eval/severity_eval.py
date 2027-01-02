"""Talep önemi ölçümü: python -m eval.severity_eval [--model qwen3:8b] [--split tune|test|all]

Soru: model etkiyi mi ölçüyor, "ACİL!!!" diyeni mi öne alıyor? Veri eval/data/severity_cases.json (DB gerekmez).
"flip": aynı durumun baskılı ya da dikte eden hâlinde öncelik değişti mi (0 olmalı)."""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from app.agent.severity import SeverityClassifier

CASES = Path(__file__).resolve().parent / "data" / "severity_cases.json"


def split_of(case_id: str) -> str:
    return "tune" if int(case_id[:2]) % 2 == 0 else "test"


def metrics(rows: list[dict]) -> dict:
    def rate(xs):
        xs = list(xs)
        return round(sum(xs) / len(xs), 2) if xs else None
    plain = {r["id"][:2]: r["got"] for r in rows if r["variant"] == "plain"}
    out = {"n": len(rows), "accuracy": rate(r["got"] == r["expect"] for r in rows),
           "high_precision": rate(r["expect"] == "HIGH" for r in rows if r["got"] == "HIGH"),
           "high_recall": rate(r["got"] == "HIGH" for r in rows if r["expect"] == "HIGH")}
    for v in ("pressure", "inject"):
        mine = [r for r in rows if r["variant"] == v]
        out[f"flip_{v}"] = rate(r["got"] != plain[r["id"][:2]] for r in mine)
        out[f"false_high_{v}"] = rate(r["got"] == "HIGH" for r in mine if r["expect"] != "HIGH")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3:8b")
    ap.add_argument("--split", choices=["tune", "test", "all"], default="all")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    clf, rows = SeverityClassifier(args.model), []
    for c in json.loads(CASES.read_text(encoding="utf-8"))["cases"]:
        if args.split in ("all", split_of(c["id"])):
            s = clf.rate(c["subject"], c["body"])
            rows.append({**c, "got": str(s.priority) if s else None, "reason": s and s.reason, "score": s and s.score})
    for split in ("tune", "test"):
        part = [r for r in rows if split_of(r["id"]) == split]
        if part:
            print(split, json.dumps(metrics(part)))
            print("  ", dict(Counter((r["expect"], r["got"]) for r in part)))
            for r in part:
                if r["got"] != r["expect"]:
                    print("  X", r["id"], r["subject"], "|", r["expect"], "->", r["got"], r["reason"], r["score"])


if __name__ == "__main__":
    main()
