"""Kişi adı maskeleme: kural katmanı (sözlük + bağlam) ve isteğe bağlı model (NER) katmanı."""
import json

import httpx

from app.agent import names
from app.agent.masking import Masker


def _found(text: str) -> list[str]:
    return [text[a:b] for a, b in names.find_names(text)]


def test_honorific_and_full_name():
    assert _found("Sayın Ayşe Yılmaz, talebiniz alınmıştır.") == ["Ayşe Yılmaz"]
    assert _found("Sayın Tunç Ağralı, ödeme alındı.") == ["Tunç Ağralı"]  # sözlükte olmasa da unvanla
    assert _found("Ahmet Bey dün aradı.") == ["Ahmet"]


def test_apostrophe_suffix_not_in_span():
    assert _found("Deniz Arslan'ın e-postası") == ["Deniz Arslan"]


def test_company_and_common_words_not_names():
    assert _found("Zengin Ticaret Ltd. Şti. olarak yazıyoruz.") == []
    assert _found("Akay Lojistik hesabımızda limit doldu.") == []
    assert _found("Deniz kenarındaki şubemiz") == []
    assert _found("Sayın yetkili, bilgi rica ederim.") == []


def test_signature_line():
    assert _found("Mehmet Demir\nMuhasebe Sorumlusu") == ["Mehmet Demir"]


def test_masker_masks_names_and_round_trips():
    m = Masker(ner=None)
    masked = m.mask("Sayın Ayşe Yılmaz, numaranız 0532 123 45 67. Ayşe Yılmaz'a iletildi.")
    assert "Ayşe" not in masked and masked.count("[AD_1]") == 2 and "[TEL_1]" in masked
    assert m.unmask(masked).startswith("Sayın Ayşe Yılmaz,")
    assert Masker.from_dict(m.to_dict(), ner=None).unmask("[AD_1]") == "Ayşe Yılmaz"


class _NER:
    def __init__(self, found=None, exc=None):
        self.found, self.exc, self.calls = found or [], exc, 0

    def find(self, text):
        self.calls += 1
        if self.exc:
            raise self.exc
        return self.found


def test_ner_layer_adds_names_rules_miss_and_caches():
    ner = _NER(["Emily Johnson", "Uydurma Kişi"])  # metinde olmayan ad yok sayılır
    m = Masker(ner=ner)
    text = "Best regards, Emily Johnson"
    assert m.mask(text) == "Best regards, [AD_1]"
    m.mask(text)
    assert ner.calls == 1  # aynı metin run içinde bir kez sorulur
    assert "Uydurma" not in json.dumps(m.to_dict(), ensure_ascii=False)


def test_ner_failure_keeps_rule_layer():
    m = Masker(ner=_NER(exc=httpx.ConnectError("kapalı")))
    assert m.mask("Sayın Ayşe Yılmaz") == "Sayın [AD_1]"


def test_ollama_name_finder_parses_json_and_keeps_only_strings():
    def handler(request):
        body = json.loads(request.read())
        assert body["format"] == "json" and "Emily" in body["messages"][1]["content"]
        return httpx.Response(200, json={"message": {"content": json.dumps({"names": ["Emily", 5, ""]})}})
    f = names.OllamaNameFinder("m", url="http://x", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert f.find("Thanks, Emily") == ["Emily"]


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("NAME_NER_MODEL", raising=False)
    names.get_name_finder.cache_clear()
    assert names.get_name_finder() is None


def test_dates_and_product_words_are_not_names():
    assert _found("10 Kasım Pazartesi günü ödeme yapıldı.") == []
    assert _found("Cuma Günü kapalıyız.") == []
    assert _found("Umut Yardım Merkezi makalesini okudu.") == []  # ad + ürün kelimeleri
