"""Türkçe ilk adlar (kişi adı kural katmanı için, app/agent/names.py).

Kaynak: Wikidata (CC0), dili Türkçe olan ad kayıtları; dosya `python -m eval.wikidata_names build` ile
üretilir (app/agent/data/tr_given_names.txt). Neden: Faker tr_TR listesinde Mehmet, Ayşe gibi en yaygın
adlar yok; elle derlenen liste altın setle aynı yazardan çıktığı için ölçümü iyimser yapıyordu.
Sınır: Wikidata bazı yaygın adları başka dile bağlamış (Ali, Abdullah, Aslı bu listede yok).
"""
from pathlib import Path

_FILE = Path(__file__).resolve().parent / "data" / "tr_given_names.txt"
COMMON_FIRST_NAMES = frozenset(
    line.strip() for line in _FILE.read_text(encoding="utf-8").splitlines()
    if line.strip() and not line.startswith("#"))
