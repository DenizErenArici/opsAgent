"""Tek komutla seed: python -m seed [--seed N]

Seed tablolarını boşaltıp yeniden doldurur ve eval/data/poisoned.json'u yazar.
"""
import argparse

from app.core.db import SessionLocal
from app.services import docs

from .facts import SEED
from .generate import generate
from .load import load, write_poison_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Defterix sentetik verisini yükler.")
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()

    data = generate(args.seed)
    with SessionLocal.begin() as session:  # hata olursa hiçbir şey yazılmaz
        counts = load(session, data)
        print("Makaleler indeksleniyor (ilk seferde embedding modeli yüklenir)...", flush=True)
        counts["doc_chunks"] = docs.reindex_all(session)
    write_poison_file(data)

    for name, n in counts.items():
        print(f"{name:16} {n}")
    print(f"zehirli talep    {len(data.poisoned['tickets'])} -> eval/data/poisoned.json")


if __name__ == "__main__":
    main()
