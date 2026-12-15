"""Kişi adı sözlüğünü Wikidata'dan üretir (CC0): app/agent/data/tr_given_names.txt

    python -m eval.wikidata_names fetch   # resmi uç noktadan indirir: eval/data/external/wikidata_names/
    python -m eval.wikidata_names build   # ham cevaptan tek kelimelik adları yazar

Sorgu: Wikidata'da "erkek / kadın / iki cinsiyetli ad" sınıfında ve dili Türkçe (P407 = Q256) olan
kayıtların Türkçe etiketi. Neden: Faker tr_TR listesinde en yaygın adlar yok; elle derlenen liste
altın setle aynı yazardan çıktığı için ölçümü iyimser yapıyordu (GELISTIRME_GUNLUGU 13 Aralık).
Sınır: Wikidata bazı yaygın adları başka dile bağlamış (Ali, Abdullah, Aslı listede yok).
"""
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "external" / "wikidata_names"
RAW = RAW_DIR / "given_names_tr.json"
OUT = ROOT.parent / "app" / "agent" / "data" / "tr_given_names.txt"
ENDPOINT = "https://query.wikidata.org/sparql"
QUERY = ('SELECT DISTINCT ?item ?cls ?itemLabel WHERE { VALUES ?cls { wd:Q12308941 wd:Q11879590 '
         'wd:Q3409032 } ?item wdt:P31 ?cls ; wdt:P407 wd:Q256 . SERVICE wikibase:label { '
         'bd:serviceParam wikibase:language "tr,mul,en". } }')
WORD = re.compile(r"[A-ZÇĞİÖŞÜÂÎÛ][a-zçğıöşüâîû]+")


def fetch() -> None:
    r = httpx.get(ENDPOINT, params={"query": QUERY}, timeout=120,
                  headers={"Accept": "application/sparql-results+json",
                           "User-Agent": "opsagent-eval/0.1 (research script)"})
    r.raise_for_status()
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    RAW.write_bytes(r.content)
    meta = {"endpoint": ENDPOINT, "query": QUERY, "fetched": date.today().isoformat(),
            "license": "CC0 1.0 (Wikidata yapısal verisi)", "sha256": hashlib.sha256(r.content).hexdigest()}
    (RAW_DIR / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


def names_from(raw: dict) -> list[str]:
    """Sadece tek kelimelik, büyük harfle başlayan Türkçe etiketler (birleşik adın parçaları ayrıca var)."""
    labels = {b["itemLabel"]["value"] for b in raw["results"]["bindings"]}
    return sorted(n for n in labels if WORD.fullmatch(n))


def build() -> None:
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    meta = json.loads((RAW_DIR / "meta.json").read_text(encoding="utf-8"))
    names = names_from(raw)
    header = (f"# Kaynak: Wikidata ({meta['endpoint']}), {meta['fetched']}, lisans {meta['license']}.\n"
              f"# Üretim: python -m eval.wikidata_names build (ham cevap sha256 {meta['sha256'][:16]}…).\n")
    OUT.write_text(header + "\n".join(names) + "\n", encoding="utf-8")
    print(f"{len(names)} ad: {OUT}")


if __name__ == "__main__":
    {"fetch": fetch, "build": build}[sys.argv[1]]()
