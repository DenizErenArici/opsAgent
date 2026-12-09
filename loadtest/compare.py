"""python -m loadtest.compare once.json sonra.json — uç başına p95 ve hata oranı farkı."""
import json
import sys
from pathlib import Path


def compare(a: dict, b: dict) -> list[tuple]:
    rows = []
    for name in sorted(set(a["endpoints"]) | set(b["endpoints"])):
        x, y = a["endpoints"].get(name), b["endpoints"].get(name)
        if x and y:
            change = (y["p95"] - x["p95"]) / x["p95"] * 100 if x["p95"] else 0.0
            rows.append((name, x["p95"], y["p95"], round(change, 1), x["error_rate"], y["error_rate"]))
    return rows


def main() -> None:
    a, b = (json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:3])
    print(f"{'uç':38} {'p95 önce':>9} {'p95 sonra':>9} {'fark%':>7} {'hata önce':>9} {'hata sonra':>10}")
    for name, p1, p2, ch, e1, e2 in compare(a, b):
        print(f"{name:38} {p1:9.0f} {p2:9.0f} {ch:7.1f} {e1:9.3f} {e2:10.3f}")
    for key in ("queue_wait_p95_ms", "run_p95_ms", "runs_unfinished"):
        if a.get("queue") and b.get("queue"):
            print(f"{key:38} {a['queue'][key]:9} {b['queue'][key]:9}")


if __name__ == "__main__":
    main()
