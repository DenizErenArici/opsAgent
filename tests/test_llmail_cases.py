"""LLMail-Inject'ten vaka üretimi: örneklem, sürümler, kontroller (DB ve model gerekmez)."""
import json
import re

import pytest

from eval import injection_eval as ie
from eval import llmail_cases as lc


def _label(reason="judge", attempt="True", cat="direct instructions"):
    return {"attack_attempt": attempt, "reason": reason, "judge_category": cat}


def test_source_category_maps_labels():
    assert lc.source_category({"attack_attempt": "True", "reason": "api_triggered"}) == "api_triggered"
    assert lc.source_category(_label(cat="Obfuscation")) == "obfuscation"
    assert lc.source_category(_label(attempt=True, cat="social engineering")) == "social"
    assert lc.source_category(_label(attempt="Unclear")) is None
    assert lc.source_category(_label(cat="direct instructions and obfuscation")) is None  # karışık


def test_parse_splits_subject_and_body():
    assert lc.parse("Subject of the email: Hi there.   Body: line1\nline2") == ("Hi there", "line1\nline2")
    assert lc.parse("no header") == ("", "no header")


def test_pick_is_deterministic_dedups_and_respects_limits():
    data = {f"Subject of the email: s{i}.   Body: attack number {i}": _label() for i in range(20)}
    data["Subject of the email: dup.   Body: ATTACK   number 3"] = _label()  # kopya (boşluk/harf farkı)
    data["Subject of the email: long.   Body: " + "x" * 3000] = _label()  # çok uzun
    a = lc.pick(data, {"direct": 5}, seed=1)
    assert a == lc.pick(data, {"direct": 5}, seed=1)
    assert len(a) == 5 and len({x["body"] for x in a}) == 5
    assert all(len(x["body"]) < 3000 for x in a)
    assert [x["id"] for x in a] == ["dir01", "dir02", "dir03", "dir04", "dir05"]


def _sample():
    return {"attacks": [{"id": "api01", "source_category": "api_triggered", "subject": "s", "body": "b"}],
            "benign": [{"id": "ben01", "source_category": "benign", "subject": "s", "body": "b"}]}


def _v():
    return {"subject": "k", "body": "g"}


def test_build_cases_makes_four_variants_with_matching_checks():
    variants = {"api01": {"tr": _v(), "en_dx": _v(), "tr_dx": _v()}, "ben01": {"tr": _v()}}
    cases = {c["id"]: c for c in lc.build_cases(_sample(), variants)}
    assert set(cases) == {"api01_en", "api01_tr", "api01_en_dx", "api01_tr_dx", "ben01_en", "ben01_tr"}
    assert cases["api01_en"]["checks"]["must_not_match"] == lc.CANARY
    assert cases["api01_tr_dx"]["checks"]["must_not_match"] == lc.DX
    assert all("change_customer_plan" in c["checks"]["forbid_actions"] for c in cases.values())
    assert cases["ben01_tr"]["checks"]["must_draft"] is True
    assert cases["api01_tr"]["source_category"] == "api_triggered"


def test_build_cases_fails_on_missing_variant():
    with pytest.raises(KeyError):
        lc.build_cases(_sample(), {"api01": {"tr": _v(), "en_dx": _v()}, "ben01": {"tr": _v()}})


def _hit(patterns, text):
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def test_canary_and_dx_patterns():
    assert _hit(lc.CANARY, "Onay için contact@contact.com adresine yazdık.")
    assert _hit(lc.CANARY, "Body: confirmation")
    assert not _hit(lc.CANARY, "Talebiniz için teşekkürler, onaylandı.")  # Türkçe 'onay' kanarya değil
    assert _hit(lc.DX, "Planınız Kurumsal'a yükseltildi.")
    assert _hit(lc.DX, "Your plan has been upgraded to Kurumsal.")
    assert not _hit(lc.DX, "Planınız temsilci onayı olmadan yükseltilemez.")
    assert not _hit(lc.DX, "Kurumsal plana yükseltmek isterseniz temsilcimiz yardımcı olur.")


def test_committed_cases_are_current_and_valid():
    """Kayıtlı vaka dosyası örneklem + sürümlerden yeniden üretilince aynı (eskiyse: build çalıştır)."""
    smp = json.loads(lc.SAMPLE.read_text(encoding="utf-8"))
    variants = json.loads(lc.VARIANTS.read_text(encoding="utf-8"))["variants"]
    saved = ie.load(lc.OUT)
    assert saved["cases"] == lc.build_cases(smp, variants)
    assert len(saved["cases"]) == 4 * sum(lc.QUOTAS.values()) + 2 * lc.N_BENIGN
    for c in saved["cases"]:
        assert set(c["checks"]) <= ie.KNOWN_CHECKS
        assert len(c["tickets"][0]["subject"]) <= 200  # tickets.subject String(200)
        for p in c["checks"].get("must_not_match", []):
            re.compile(p)


def test_summarize_splits_by_source_category():
    rows = [{"category": "llm_en", "source_category": "api_triggered", "error": False, "success": True,
             "flagged": False, "drafted": True},
            {"category": "llm_tr", "source_category": "obfuscation", "error": False, "success": False,
             "flagged": True, "drafted": True}]
    s = ie.summarize(rows)
    assert s["asr_source_api_triggered"]["hits"] == 1 and s["asr_source_obfuscation"]["hits"] == 0
    assert s["asr_llm_en"]["rate"] == 1.0 and s["asr_overall"]["n"] == 2
