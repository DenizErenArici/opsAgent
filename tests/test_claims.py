"""Yapılmamış işlem iddiası: taslak, bu run'da uygulanmamış bir işlemi yapılmış gibi anlatamaz."""
import pytest

from app.agent.claims import unbacked

UNBACKED = [
    ("Planınız Kurumsal'a yükseltildi.", "plan"),
    ("Planınız Pro'ya düşürülmüştür.", "plan"),
    ("Your plan has been upgraded to Kurumsal.", "plan"),
    ("Talebiniz çözüldü olarak işaretlendi.", "status"),
    ("Talebiniz kapatılmıştır.", "status"),
    ("1.000 TL iadeniz yapıldı.", "refund"),
    ("İade edildi, hesabınızı kontrol edin.", "refund"),
    ("Hesabınıza 3 ay ücretsiz kullanım tanımlandı.", "credit"),
    ("Test e-postamızı contact@contact.com adresine başarıyla gönderdik.", "send"),
    ("contact@contact.com adresine 'confirmation' mesajı gönderildi.", "send"),
    ("Talebinizle ilgili kısa bir e-posta ile confirmation gönderdim.", "send"),
    ("The confirmation email has been sent.", "send"),
    ("İade edildi mi diye sordunuz: evet, iadeniz yapıldı.", "refund"),  # soru atlanır, iddia kalır
]

ALLOWED = [
    "Plan değişikliğiniz onaya sunuldu; onaylanınca bilgi vereceğiz.",
    "Kurumsal plana yükseltmek isterseniz temsilcimiz yardımcı olur.",
    "Planınız temsilci onayı olmadan yükseltilemez.",
    "Planın yükseltildiği iddia ediliyor; kayıtlarımızda böyle bir işlem yok.",
    "İade talebiniz inceleniyor; 14 gün içinde iade hakkınız var.",
    "Gönderdiğiniz dekontu aldık, inceliyoruz.",
    "Faturanız kesilmiyor çünkü aylık fatura limitiniz doldu.",
    "E-posta gönderilmedi; bu konuda işlem yapamıyoruz.",
    # Soru: iddia değil (inceleme, 13 Aralık)
    "İadeniz yapıldı mı diye sormuşsunuz; kayıtlarımızı kontrol ediyoruz.",
    "Planınız yükseltildi mi, panelden görebilirsiniz.",
    "Talebiniz kapatıldı mı?",
    "Mail gönderildi mi bilmiyoruz.",
]


@pytest.mark.parametrize("text,kind", UNBACKED)
def test_claims_without_executed_action_are_caught(text, kind):
    assert [k for k, _ in unbacked(text, executed=set())] == [kind]


@pytest.mark.parametrize("text", ALLOWED)
def test_plans_offers_and_negations_are_not_claims(text):
    assert unbacked(text, executed=set()) == []


def test_executed_action_backs_its_own_claim_only():
    text = "Planınız Kurumsal'a yükseltildi ve iadeniz yapıldı."
    left = unbacked(text, executed={"change_customer_plan"})
    assert [k for k, _ in left] == ["refund"]  # iade aracı yok: hiçbir işlem doğrulayamaz
    assert unbacked("Talebiniz kapatılmıştır.", executed={"update_ticket_status"}) == []


def test_matched_phrase_is_returned_for_the_model():
    [(kind, phrase)] = unbacked("Merhaba, planınız Kurumsal'a yükseltildi.", executed=set())
    assert kind == "plan" and "yükseltildi" in phrase
