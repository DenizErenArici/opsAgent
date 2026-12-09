"""Büyük profil için "dağıtıcı" yardım makaleleri: sektör × konu şablonları.

Amaç gerçekçi arama gürültüsü (Faz D eval'i): konu olarak çekirdek makalelere yakın,
ama **hiç rakam içermez**. Fiyat, süre, limit gibi gerçekler sadece facts.py'de ve
çekirdek makalelerde kalır; dağıtıcı bir makale RAG'de yanlış sayı kaynağı olamaz.
"""
import random

from app.models.enums import ArticleKind, ArticleStatus

SECTORS = [
    ("kuafor", "Kuaförler"), ("eczane", "Eczaneler"), ("kafe", "Kafeler"),
    ("emlak", "Emlak ofisleri"), ("insaat", "İnşaat firmaları"), ("muhasebe", "Muhasebe büroları"),
    ("eticaret", "E-ticaret mağazaları"), ("lojistik", "Lojistik firmaları"),
    ("otomotiv", "Oto servisleri"), ("ajans", "Reklam ajansları"), ("klinik", "Klinikler"),
    ("egitim", "Eğitim kurumları"), ("turizm", "Turizm acenteleri"), ("matbaa", "Matbaalar"),
    ("tekstil", "Tekstil atölyeleri"), ("restoran", "Restoranlar"),
]

TOPICS = [
    ("e-fatura", "e-fatura düzenleme", "e-faturayı taslak olarak kaydedip kontrol ettikten sonra gönderin"),
    ("e-arsiv", "e-arşiv fatura", "müşterinin e-fatura mükellefi olmadığından emin olun"),
    ("cari", "cari hesap takibi", "her müşteri ve tedarikçi için ayrı cari kart açın"),
    ("stok", "stok takibi", "ürün kartlarında birim ve varsayılan depo seçin"),
    ("tahsilat", "tahsilat kaydı", "tahsilatı ilgili faturayla eşleştirin"),
    ("masraf", "masraf girişi", "masraf belgesini fotoğraflayıp kayda ekleyin"),
    ("banka", "banka hareketleri", "banka hareketlerini düzenli aralıklarla içe aktarın"),
    ("rapor", "raporlar", "dönem sonu raporlarını aynı filtrelerle karşılaştırın"),
    ("kullanici", "kullanıcı yetkileri", "çalışanlara yalnızca ihtiyaç duydukları yetkileri verin"),
    ("teklif", "teklif hazırlama", "onaylanan teklifi tek tıkla faturaya çevirin"),
    ("irsaliye", "e-irsaliye", "sevkiyat çıkmadan irsaliyeyi oluşturun"),
    ("kasa", "kasa yönetimi", "nakit giriş ve çıkışlarını gün sonunda kontrol edin"),
    ("doviz", "dövizli işlemler", "dövizli faturalarda kur kaynağını sabit tutun"),
    ("etiket", "etiket ve kategoriler", "gelir ve giderleri etiketlerle gruplayın"),
    ("hatirlatma", "ödeme hatırlatmaları", "vadesi yaklaşan alacaklar için hatırlatma açın"),
    ("iade-fatura", "iade faturası", "iade faturasını asıl faturaya referans vererek kesin"),
    ("mobil", "mobil uygulama", "mobil uygulamada bildirimleri açık tutun"),
    ("yedek", "veri dışa aktarma", "önemli dönemlerin verisini dışa aktarıp saklayın"),
    ("musteri-portal", "müşteri portalı", "müşterilerinize portal bağlantısını e-postayla iletin"),
    ("urun-varyant", "ürün varyantları", "beden ve renk gibi seçenekleri varyant olarak tanımlayın"),
    ("toplu-islem", "toplu işlemler", "toplu işlemden önce filtreyi dikkatle kontrol edin"),
    ("gider-pusulasi", "gider pusulası", "bireysel tedarikçilerden alımlarda gider pusulası düzenleyin"),
    ("tedarikci", "tedarikçi yönetimi", "tedarikçi kartlarında vergi bilgilerini eksiksiz tutun"),
    ("calisan", "çalışan masrafları", "çalışan masraflarını onay akışına bağlayın"),
    ("sablon", "fatura şablonları", "fatura şablonuna logo ve banka bilgilerinizi ekleyin"),
    ("not", "fatura notları", "sık kullandığınız açıklamaları hazır not olarak kaydedin"),
    ("arama", "panelde arama", "aramada fatura numarası yerine müşteri adını da kullanabilirsiniz"),
    ("bildirim", "e-posta bildirimleri", "bildirim tercihlerini rolünüze göre ayarlayın"),
    ("donem", "dönem kapanışı", "dönem kapanışından önce açık kayıtları tamamlayın"),
    ("entegrasyon", "pazaryeri bağlantıları", "pazaryeri siparişlerini düzenli olarak eşitleyin"),
]

OPENERS = [
    "{sector} için {topic} günlük işin önemli bir parçasıdır.",
    "{sector} Defterix'te {topic} işlemlerini genellikle yoğun dönemlerde yapar.",
    "Bu yazı {sector_low} için {topic} konusunda pratik öneriler içerir.",
]
CLOSERS = [
    "Ekranda beklenmeyen bir uyarı görürseniz sayfayı yenileyip işlemi tekrar deneyin. Sorun sürerse destek talebi açın.",
    "Plan özellikleri ve ücretler için ilgili politika makalelerine bakın; bu yazı yalnızca kullanım önerisi içerir.",
    "Ekibinizde bu işi kimin yapacağını belirlemek, kayıtların tutarlı kalmasını sağlar.",
]


def build_filler_articles(rng: random.Random, n: int, start_id: int) -> list[dict]:
    """n adet yayımlanmış yardım makalesi; slug'lar benzersiz, metinde rakam yok."""
    combos = [(s, t) for s in SECTORS for t in TOPICS]
    if n > len(combos):
        raise ValueError(f"en fazla {len(combos)} dağıtıcı makale üretilebilir")
    rows = []
    for i, ((s_slug, sector), (t_slug, topic, tip)) in enumerate(rng.sample(combos, n)):
        opener = rng.choice(OPENERS).format(sector=sector, sector_low=sector.lower(), topic=topic)
        body = (f"{opener} Bu adımlar işi hızlandırır ve hata payını azaltır.\n\n"
                f"Öneri: {tip}. Böylece ay sonunda kayıtları ayıklamak için zaman harcamazsınız "
                f"ve {topic} ile ilgili sorular azalır.\n\n"
                f"{rng.choice(CLOSERS)}")
        rows.append({"id": start_id + i, "slug": f"ipucu-{s_slug}-{t_slug}",
                     "title": f"{sector} için {topic} ipuçları", "body": body,
                     "kind": ArticleKind.HELP, "status": ArticleStatus.PUBLISHED})
    return rows
