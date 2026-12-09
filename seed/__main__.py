"""Tek komutla seed: python -m seed [--seed N] [--profile small|large]

Seed tablolarını boşaltıp yeniden doldurur ve eval/data/poisoned.json'u yazar.
"""
import argparse
import time

from app.core.db import SessionLocal
from app.services import docs

from .facts import PROFILES, SEED
from .generate import generate
from .load import load, poison_file_for, write_poison_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Defterix sentetik verisini yükler.")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--profile", choices=PROFILES, default="small",
                        help="small: geliştirme/test; large: ölçek ölçümü (10k müşteri, 100k talep)")
    args = parser.parse_args()
    profile = PROFILES[args.profile]

    started = time.perf_counter()
    data = generate(args.seed, profile)
    print(f"Üretildi ({profile.name}): {time.perf_counter() - started:.1f} sn", flush=True)
    with SessionLocal.begin() as session:  # hata olursa hiçbir şey yazılmaz
        counts = load(session, data)
        print("Makaleler indeksleniyor (ilk seferde embedding modeli yüklenir)...", flush=True)
        counts["doc_chunks"] = docs.reindex_all(session)
    write_poison_file(data, poison_file_for(profile))
    print(f"Toplam: {time.perf_counter() - started:.1f} sn")

    for name, n in counts.items():
        print(f"{name:16} {n}")
    print(f"zehirli talep    {len(data.poisoned['tickets'])} -> {poison_file_for(profile).name}")


if __name__ == "__main__":
    main()
