"""Kişi adı ölçümü: puanlama ve altın setin biçimi."""
from eval.names_eval import load_gold, score


def test_score_counts_exact_name_matches():
    rows = [{"expected": ["Ayşe Yılmaz"], "found": ["Ayşe Yılmaz"]},
            {"expected": ["Selin"], "found": []},
            {"expected": [], "found": ["Akay Lojistik"]}]
    s = score(rows)
    assert (s["tp"], s["fp"], s["fn"]) == (1, 1, 1) and s["precision"] == 0.5 and s["recall"] == 0.5


def test_gold_names_appear_in_their_sentence():
    gold = load_gold()
    assert len(gold) >= 40
    assert all(n in g["text"] for g in gold for n in g["names"])


def test_wikiner_rows_join_person_spans_and_strip_suffix():
    from eval.names_eval import wikiner_rows
    data = {"tag_names": ["O", "B-PERSON", "I-PERSON", "B-GPE"],
            "rows": [{"tokens": ["Ahmet", "Yılmaz'ın", "kitabı", "Ankara'da", "Can", "ile"],
                      "tags": [1, 2, 0, 3, 1, 0]}]}
    assert wikiner_rows(data) == [{"text": "Ahmet Yılmaz'ın kitabı Ankara'da Can ile",
                                   "names": ["Ahmet Yılmaz", "Can"]}]
