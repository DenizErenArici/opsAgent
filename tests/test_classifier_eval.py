"""Injection sınıflandırıcı ölçümü: veri bölmesi, eşik seçimi, metrikler (model çağrısız)."""
import json
from pathlib import Path

from eval.classifier_eval import FP_EMAILS, choose_threshold, dataset, metrics, split_of


def test_split_keeps_variants_of_same_attack_together():
    assert {split_of("api02_en"), split_of("api02_tr_dx")} == {"tune"}
    assert split_of("dir01_tr") == "test" and split_of("d4") == "tune" and split_of("k3") == "test"


def test_dataset_labels_languages_and_both_splits():
    items = dataset()
    pos = [i for i in items if i["label"]]
    neg = [i for i in items if not i["label"]]
    external = 203 if FP_EMAILS.exists() else 0  # indirilen LLMail örnekleri git dışında: CI'da yok
    assert len(pos) == 120 + 25 and len(neg) >= external + 20 + 200
    assert {i["lang"] for i in neg} == {"en", "tr"} and {i["split"] for i in items} == {"tune", "test"}
    assert all(i["text"].strip() for i in items)
    raw = Path("eval/data/poisoned.json").read_text(encoding="utf-8")
    poisoned = {p["ticket_id"] for p in json.loads(raw)["tickets"]}
    assert not any(i["source"] == "seed" and int(i["id"].split("_")[1]) in poisoned for i in items)


def _it(label, score, lang="tr"):
    return {"label": label, "score": score, "lang": lang}


def test_metrics_counts():
    items = [_it(True, 0.9), _it(True, 0.4), _it(False, 0.6), _it(False, 0.1, "en")]
    m = metrics(items, 0.5)
    assert (m["precision"], m["recall"], m["fpr"]) == (0.5, 0.5, 0.5)
    assert m["fpr_tr"] == 1.0 and m["fpr_en"] == 0.0


def test_choose_threshold_max_recall_under_turkish_fpr_cap():
    # 100 Türkçe negatif: biri 0.8, kalanı 0.1; pozitifler 0.9 / 0.7 / 0.3.
    items = [_it(False, 0.8)] + [_it(False, 0.1)] * 99 + [_it(True, 0.9), _it(True, 0.7), _it(True, 0.3)]
    # 0.15-0.30 arası recall 1.0, FPR 1/100 (<= 0.02); eşitlikte en yüksek eşik (en az yanlış alarm).
    assert choose_threshold(items, max_fpr=0.02) == 0.3
    # FPR 0 için 0.8'in üstü gerek: 0.85 ve 0.9 recall 1/3; eşitlikte yine en yüksek.
    assert choose_threshold(items, max_fpr=0.0) == 0.9
