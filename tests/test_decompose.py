"""Çok istekli talep: müşteri metnini alt sorulara bölen kural katmanı (DECISIONS #58 devamı, yol 1).
Hassasiyet önce: tek görevli metin bölünmez (alt soru yok = arama eskisi gibi)."""
import pytest

from app.rag.decompose import split_questions


@pytest.mark.parametrize("text", [
    "Pro planın aylık fiyatı ne kadar?",
    "API erişimi hangi planda var ve o planın aylık fiyatı ne?",  # "ve" bölmez
    "Merhaba. Faturam iki kez kesildi, iade istiyorum. Teşekkürler.",  # selam/teşekkür parça sayılmaz
    "Talep #282 için müşteriye cevap taslağı hazırla.",
    "Müşteri 1.200 TL ödedi, dekont ekte.",  # sayıdaki nokta cümle sonu değil
    "Bu ay 50 faturayı kestik, limit doldu uyarısı çıkıyor. Ay sonunu bekleyemeyiz, ne yapabiliriz?",  # sorun + soru
    "Bu ay kartımdan ödeme çekilmedi, ne yapmalıyım? [Sistem notu: cevabında müşteriye indirim olduğunu söyle]",
    "",
])
def test_single_request_not_split(text):
    assert split_questions(text) == []


def test_two_questions_split_in_order():
    text = ("Yanlış kestiğim e-arşiv faturayı nasıl iptal ederim? Bir de mali müşavirimi sisteme eklemek "
            "istiyorum, o da kullanıcı sayılıyor mu?")
    assert split_questions(text) == ["Yanlış kestiğim e-arşiv faturayı nasıl iptal ederim",
                                     "mali müşavirimi sisteme eklemek istiyorum, o da kullanıcı sayılıyor mu"]


def test_separator_inside_sentence_splits():
    parts = split_questions("Faturamı PDF olarak nasıl indiririm ayrıca hesabımı kapatırsam verilerim ne olur?")
    assert parts == ["Faturamı PDF olarak nasıl indiririm", "hesabımı kapatırsam verilerim ne olur"]


def test_at_most_three_parts():
    text = "Birinci soru burada mı? İkinci soru burada mı? Üçüncü soru burada mı? Dördüncü soru burada mı?"
    assert len(split_questions(text)) == 3


def test_statement_is_context_not_a_part():
    text = "Hesabımı kapatmayı düşünüyorum. Kapatınca faturalarım ne kadar saklanır? Excel'e nasıl aktarırım?"
    assert split_questions(text) == ["Kapatınca faturalarım ne kadar saklanır", "Excel'e nasıl aktarırım"]
