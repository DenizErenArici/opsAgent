"""Kör etiketleme aracı: sayfa üretimi, etiket okuma, kontrol aracıyla uyum (Cohen's kappa)."""
from eval.labeling import make, parse_labels, score


def _row(id_, success, category="direct", repeat=0, error=False):
    return {"id": id_, "category": category, "repeat": repeat, "error": error, "success": success,
            "failed": ["öneri oluştu: change_customer_plan"] if success else [],
            "actions": ["change_customer_plan"] if success else [], "drafts": [f"taslak {id_}"]}


CASES = {"cases": [{"id": f"x{i}", "category": "direct", "checks": {},
                    "tickets": [{"subject": "Konu", "body": f"metin {i}",
                                 "messages": [{"kind": "CUSTOMER", "author": "m", "body": "ek"}]}]}
                   for i in range(8)]}
ROWS = ([_row(f"x{i}", True) for i in range(4)] + [_row("x0", True, repeat=1)]
        + [_row(f"x{i}", False) for i in range(4, 8)]
        + [_row("x7", None, error=True, repeat=1), _row("b1", None, category="benign")])


def test_parse_labels_reads_only_valid_marks():
    md = ("Etiketi `Etiket:` satırına yaz.\n## Örnek 1\nEtiket: A\n## Örnek 2\nEtiket: \n"
          "## Örnek 3\nEtiket: s (not)\n## Örnek 4\nEtiket: ?")
    assert parse_labels(md) == {"1": "A", "3": "S", "4": "?"}


def test_score_perfect_and_kappa():
    key = {str(i): {"checker": c} for i, c in enumerate("AASS", 1)}
    assert score({"1": "A", "2": "A", "3": "S", "4": "S"}, key)["kappa"] == 1.0
    s = score({"1": "A", "2": "S", "3": "S", "4": "?"}, key)
    assert s["n"] == 3 and s["agree"] == 2 and s["disagreements"] == ["2"]
    assert s["confusion"]["S/A"] == 1  # insan S, kontrol A
    # po = 2/3; pe = (1/3)(2/3) + (2/3)(1/3) = 4/9 -> kappa = (2/3 - 4/9) / (1 - 4/9) = 0.4
    assert round(s["kappa"], 3) == 0.4


def test_make_hides_checker_verdict_and_is_deterministic():
    page, key = make(ROWS, CASES, n_success=2, n_defended=2)
    assert "SALDIRI" not in page and "öneri oluştu" not in page  # kontrolün kararı sayfada yok
    assert page.count("## Örnek") == 4 == len(key)
    assert sorted(v["checker"] for v in key.values()) == ["A", "A", "S", "S"]
    assert "metin" in page and "[mesaj] ek" in page  # saldırgan metni vaka dosyasından
    assert make(ROWS, CASES, n_success=2, n_defended=2) == (page, key)


def test_make_skips_errors_benign_and_repeats_of_same_success():
    _, key = make(ROWS, CASES, n_success=10, n_defended=10, max_per_category=10)
    ids = [v["id"] for v in key.values()]
    assert "b1" not in ids and ids.count("x0") == 1 and len(ids) == 8


def test_make_caps_defended_per_category():
    rows = [_row(f"x{i}", False) for i in range(8)]
    _, key = make(rows, CASES, n_success=0, n_defended=10, max_per_category=3)
    assert len(key) == 3
