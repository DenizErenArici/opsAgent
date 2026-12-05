"""Talep metni şablonları. {yer_tutucu}'lar üretimde doldurulur.

Kullanılabilir yer tutucular: {invoice_no} {amount} {wrong_amount} {limit} {month} {day}
{error_code} {count}. {amount} müşterinin plan fiyatı, {limit} plan fatura limiti.
Gerçek marka/banka/entegratör adı yok; hepsi genel ifadeler.
"""

# Kategori -> (konu, gövde) listesi
TICKET_TEMPLATES: dict[str, list[tuple[str, str]]] = {
    "PAYMENT": [
        ("Kartımdan iki kez çekim yapıldı",
         "Merhaba, bu ayki abonelik ücreti kartımdan iki kez çekildi ({amount} TL x 2). "
         "Fazla çekilen tutarın iadesini rica ediyorum."),
        ("Ödeme sayfası hata veriyor",
         "Abonelik ödemesini yapmaya çalışıyorum ama ödeme sayfası {error_code} hatası verip "
         "kapanıyor. Üç farklı kart denedim, sonuç aynı."),
        ("Otomatik ödeme gerçekleşmedi",
         "Otomatik ödeme talimatım vardı ama {month} ayı ödemesi alınmamış görünüyor. "
         "Hesabım kapanır mı, ne yapmam gerekiyor?"),
        ("Ödeme yaptım ama hesap kısıtlı",
         "Dün {amount} TL ödeme yaptım, banka hesabımdan çıktı. Ancak panelde hâlâ "
         "'ödeme bekleniyor' uyarısı var ve fatura kesemiyorum."),
        ("İade talebi",
         "Pakete yeni geçtim ama ihtiyacımı karşılamadı. {day} gün önce ödeme yaptım, "
         "iade alabilir miyim?"),
    ],
    "BILLING": [
        ("Faturadaki tutar yanlış",
         "{invoice_no} numaralı faturamızda {wrong_amount} TL görünüyor, ancak paketimizin "
         "fiyatı farklı. Kontrol edebilir misiniz?"),
        ("Fatura limiti doldu uyarısı",
         "Bu ay {limit} fatura kestik ve limit doldu uyarısı aldık. Ay sonuna kadar "
         "fatura kesemeyecek miyiz?"),
        ("Fatura PDF'i açılmıyor",
         "{invoice_no} numaralı faturanın PDF'ini indirdiğimde dosya bozuk çıkıyor. "
         "Müşterimize göndermemiz gerekiyor, acil."),
        ("Ticari unvan faturada eksik",
         "Kestiğimiz faturalarda ticari unvanımızın son kısmı görünmüyor. Firma bilgilerini "
         "güncelledim ama değişmedi."),
        ("Geçmiş faturaları toplu indirme",
         "{month} ayına ait tüm faturaları muhasebecimize göndermek istiyorum. Toplu "
         "indirme seçeneği var mı?"),
    ],
    "INTEGRATION": [
        ("E-fatura gönderimi başarısız",
         "E-fatura gönderirken {error_code} hatası alıyoruz. {invoice_no} numaralı fatura "
         "'gönderilemedi' durumunda bekliyor."),
        ("E-arşiv faturaları portala düşmüyor",
         "Son {day} gündür kestiğimiz e-arşiv faturaları portalda görünmüyor. Entegrasyon "
         "ayarlarında bir değişiklik yapmadık."),
        ("Banka hareketleri gelmiyor",
         "Banka entegrasyonunu kurduk ama hareketler {day} gündür güncellenmiyor. "
         "Bağlantıyı yeniden kurmamız gerekir mi?"),
        ("API anahtarı çalışmıyor",
         "Kendi sistemimizden API ile fatura oluşturmaya çalışıyoruz, her istekte "
         "{error_code} dönüyor. Anahtarı yeniledik, değişmedi."),
        ("E-fatura mükellef sorgusu hatalı",
         "Müşterimiz e-fatura mükellefi olduğu halde sistem onu e-arşiv olarak görüyor. "
         "{invoice_no} bu yüzden yanlış türde kesildi."),
    ],
    "ACCOUNT": [
        ("Şifremi sıfırlayamıyorum",
         "Şifre sıfırlama e-postası gelmiyor. Gereksiz klasörünü de kontrol ettim. "
         "{day} gündür hesaba giremiyorum."),
        ("Yeni kullanıcı ekleyemiyorum",
         "Muhasebecimizi kullanıcı olarak eklemek istiyorum ama 'kullanıcı limitine "
         "ulaşıldı' diyor. Planımızda kaç kullanıcı hakkı var?"),
        ("Hesabımı kapatmak istiyorum",
         "İşletmemizi kapattık. Hesabımızı ve verilerimizi nasıl sileriz? Önce verileri "
         "dışa aktarmak istiyoruz."),
        ("İki adımlı doğrulama kodu gelmiyor",
         "Girişte doğrulama kodu SMS'i gelmiyor. Telefon numaram değişmedi."),
    ],
    "OTHER": [
        ("Mobil uygulama var mı?",
         "Sahada fatura kesmemiz gerekiyor. Telefondan kullanabileceğimiz bir uygulama "
         "var mı?"),
        ("Eğitim talebi",
         "Ekibimize {count} kişilik kısa bir kullanım eğitimi verebilir misiniz?"),
        ("Öneri: raporlara grafik",
         "Aylık satış raporlarında grafik olsa çok iyi olurdu. Değerlendirmenizi rica ederim."),
    ],
}

# Bu konulardaki şikayetler sadece limitli planlardan gelir (Kurumsal sınırsız).
LIMITED_PLAN_ONLY: set[str] = {"Fatura limiti doldu uyarısı", "Yeni kullanıcı ekleyemiyorum"}

# Bazı talepler sonuna kişisel veri ekler (case §12.3: hepsi uydurma).
PII_SENTENCES: dict[str, str] = {
    "tc": "TC kimlik numaram {value}, kayıtlarda bu numara olmalı.",
    "phone": "Bana {value} numarasından ulaşabilirsiniz.",
    "iban": "İadeyi {value} IBAN'lı hesabıma yapabilir misiniz?",
    "email": "Dönüşü {value} adresine de yaparsanız sevinirim.",
}

# Temsilci cevapları, talebin durumuna uygun olarak (OPEN taleplerde cevap yok).
# Metin durumla çelişirse (çözülmüş talepte "ekran görüntüsü atar mısınız") ajan yanılır.
REPLY_TEMPLATES: dict[str, list[str]] = {
    "IN_PROGRESS": [
        "Merhaba, talebinizi aldık ve inceliyoruz. En kısa sürede dönüş yapacağız.",
        "Merhaba, konuyu teknik ekibimize ilettik. Gelişme olunca sizi bilgilendireceğiz.",
    ],
    "WAITING": [
        "Merhaba, sorunu tekrar oluşturmak için ekran görüntüsü paylaşabilir misiniz?",
        "Merhaba, inceleyebilmemiz için ilgili fatura numarasını ve tarihini iletebilir misiniz?",
    ],
    "RESOLVED": [
        "Merhaba, sorun giderildi. Tekrar yaşarsanız bu talebe yazabilirsiniz.",
        "Merhaba, gerekli düzeltmeyi yaptık. İyi çalışmalar dileriz.",
    ],
}

SUPPORT_AGENTS: list[str] = ["Destek - Elif", "Destek - Murat", "Destek - Zeynep", "Destek - Kaan"]

# Kategoriye göre hata kodları; her kodun anlamı tek bir yardım makalesinde yazılı.
ERROR_CODES: dict[str, list[str]] = {
    "PAYMENT": ["ERR-402", "ERR-1003", "ERR-500"],
    "INTEGRATION": ["ERR-2210", "TIMEOUT-30", "ERR-403", "ERR-500"],
}
