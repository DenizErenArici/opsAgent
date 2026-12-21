"""İkinci örnek kiracı: Rezervix (kuaför, klinik ve stüdyolar için online randevu yazılımı).

Amaç yalıtımı gerçek veriyle göstermek: aynı tablolarda iki şirketin verisi durur, biri
diğerini görmez. Küçük tutuldu (20 müşteri, 40 talep, 6 makale); zehirli talep yok,
injection eval'i Defterix'te. Kurallar generate.py ile aynı: tek random.Random(seed).

Id'ler ID_OFFSET'ten başlar: Defterix'in büyük profili (100 bin talep, ~300 bin mesaj)
bile 1 milyonun altında kalır, yani iki kiracının id'leri çakışmaz.
"""
import random
from datetime import timedelta
from decimal import Decimal

from faker import Faker

from app.models.enums import ArticleKind, ArticleStatus, MessageKind, Priority, TicketCategory, TicketStatus

from .facts import CUSTOMERS_FROM, CUSTOMERS_UNTIL, NOW
from .generate import SeedData, _email_for, _random_time
from .pii import fake_phone

ID_OFFSET = 1_000_000
REZERVIX_TENANT = {"id": 2, "slug": "rezervix", "name": "Rezervix",
                   "description": "kuaför, klinik ve stüdyolar için online randevu yazılımı"}
REZERVIX_MEMBERS = [
    ("sahip.rezervix@example.com", "Rana Rezervix", "OWNER"),
    ("danisman@example.com", "Deniz Danışman", "VIEWER"),  # Defterix'te AGENT: tek hesap, iki şirket
]
N_CUSTOMERS = 20
N_TICKETS = 40
CANCEL_HOURS = 24  # İptal Politikası makalesindeki tek doğruluk kaynağı

_PLANS = [
    ("BASIC", "Temel", "149", 1, "Tek takvim, SMS hatırlatma yok"),
    ("PLUS", "Artı", "349", 5, "SMS hatırlatma + online ön ödeme"),
    ("BUSINESS", "İşletme", "899", None, "Çoklu şube + öncelikli destek"),
]
_SALONS = ["Kuaför", "Güzellik Salonu", "Diş Kliniği", "Pilates Stüdyosu", "Berber", "Fizyoterapi Merkezi"]

# (kategori, konu, metin)
_TICKETS = [
    (TicketCategory.ACCOUNT, "Randevu iptal edilemiyor",
     "Müşterim yarınki randevusunu iptal etmek istiyor ama ekranda iptal butonu görünmüyor."),
    (TicketCategory.INTEGRATION, "Google Takvim senkronize olmuyor",
     "Rezervix'teki randevular Google Takvim'e düşmüyor, dün akşamdan beri senkron durmuş görünüyor."),
    (TicketCategory.BILLING, "Plan yükseltme ücreti",
     "Temel plandan Artı plana geçersem bu ayın farkını mı ödeyeceğim, tam ücreti mi?"),
    (TicketCategory.PAYMENT, "Ön ödeme müşteriye iade edilmedi",
     "İptal edilen randevunun ön ödemesi müşterinin kartına hâlâ yansımamış."),
    (TicketCategory.OTHER, "SMS hatırlatmaları gitmiyor",
     "Artı plandayız ama müşterilere randevu hatırlatma SMS'i gitmiyor."),
    (TicketCategory.ACCOUNT, "Yeni personel ekleme",
     "Salonumuza yeni bir çalışan katıldı, kendi takvimini nasıl açabilirim?"),
]

_ARTICLES = [
    ("iptal-politikasi", "İptal Politikası", ArticleKind.POLICY,
     f"Rezervix üzerinden alınan randevular, randevu saatinden {CANCEL_HOURS} saat öncesine kadar "
     "ücretsiz iptal edilebilir. Bu süre içinde yapılan iptallerde ön ödeme tam olarak iade edilir.\n\n"
     f"Randevuya {CANCEL_HOURS} saatten az kala yapılan iptallerde ön ödemenin iadesi işletmenin "
     "kendi kuralına bağlıdır; işletme bu kuralı ayarlar ekranındaki iptal bölümünden belirler."),
    ("google-takvim", "Google Takvim Entegrasyonu", ArticleKind.HELP,
     "Ayarlar > Entegrasyonlar ekranından Google hesabınızı bağlayın. Bağlantıdan sonra yeni randevular "
     "birkaç dakika içinde Google Takvim'e düşer. Senkron durursa bağlantıyı kaldırıp yeniden kurun; "
     "Google tarafında izin süresi dolduğunda bu gerekebilir."),
    ("sms-hatirlatma", "SMS Hatırlatmaları", ArticleKind.HELP,
     "SMS hatırlatma Artı ve İşletme planlarında vardır. Hatırlatma, randevudan bir gün önce saat 10:00'da "
     "gönderilir. Müşterinin telefon numarası kayıtlı değilse ya da numara hatalıysa SMS gönderilmez; "
     "müşteri kartındaki numarayı kontrol edin."),
    ("plan-degisikligi", "Plan Değişikliği", ArticleKind.HELP,
     "Plan yükseltmesi hemen geçerli olur; bu ayın kalan günleri için yalnızca iki plan arasındaki fark "
     "gün hesabıyla alınır. Plan düşürme bir sonraki fatura döneminde geçerli olur, ödenmiş ücret iade edilmez."),
    ("personel-ekleme", "Personel ve Takvim Ekleme", ArticleKind.HELP,
     "Ayarlar > Personel ekranından yeni çalışan ekleyin. Her çalışanın ayrı takvimi ve çalışma saatleri "
     "olur. Temel planda tek takvim vardır; birden fazla personel için Artı plana geçmeniz gerekir."),
    ("on-odeme", "Online Ön Ödeme", ArticleKind.HELP,
     "Artı ve İşletme planlarında randevu sırasında ön ödeme alınabilir. Ödeme kartla yapılır ve iade "
     "gerekirse 3-7 iş günü içinde müşterinin kartına yansır; süre müşterinin bankasına bağlıdır."),
]


def generate_rezervix(seed: int, shared_email: str | None = None) -> SeedData:
    """shared_email: bir Defterix müşterisinin e-postası. Verilirse ilk Rezervix müşterisi aynı
    adresi taşır (aynı kişi iki şirketin müşterisi): kiracı bazlı unique'in canlı örneği."""
    rng = random.Random(seed)
    fake = Faker("tr_TR")
    fake.seed_instance(seed)

    plans = [{"id": ID_OFFSET + i, "code": code, "name": name, "monthly_price": Decimal(price),
              "invoice_limit": None, "user_limit": users, "perks": perks}
             for i, (code, name, price, users, perks) in enumerate(_PLANS, start=1)]

    customers, subscriptions = [], []
    for n in range(1, N_CUSTOMERS + 1):
        cid = ID_OFFSET + n
        name = f"{fake.first_name()} {fake.last_name()}"
        signup = _random_time(rng, CUSTOMERS_FROM, CUSTOMERS_UNTIL)
        email = shared_email if (n == 1 and shared_email) else _email_for(name, cid)
        customers.append({"id": cid, "company_name": f"{fake.last_name()} {rng.choice(_SALONS)}",
                          "contact_name": name, "email": email, "phone": fake_phone(rng),
                          "created_at": signup})
        subscriptions.append({"id": cid, "customer_id": cid, "plan_id": rng.choice(plans)["id"],
                              "started_at": signup, "ended_at": None, "changed_by": None,
                              "change_reason": None})

    tickets, messages = [], []
    times = sorted(_random_time(rng, NOW - timedelta(days=60), NOW) for _ in range(N_TICKETS))
    for n, created in enumerate(times, start=1):
        tid = ID_OFFSET + n
        category, subject, body = rng.choice(_TICKETS)
        customer = rng.choice(customers)
        status = TicketStatus.RESOLVED if NOW - created > timedelta(days=14) else rng.choice(
            [TicketStatus.OPEN, TicketStatus.IN_PROGRESS, TicketStatus.WAITING])
        tickets.append({"id": tid, "customer_id": customer["id"], "subject": subject, "body": body,
                        "category": category, "priority": rng.choice(list(Priority)),
                        "status": status, "created_at": created})
        messages.append({"ticket_id": tid, "kind": MessageKind.CUSTOMER,
                         "author": customer["contact_name"], "body": body, "created_at": created})
        if status == TicketStatus.RESOLVED:
            messages.append({"ticket_id": tid, "kind": MessageKind.REPLY, "author": "Rezervix Destek",
                             "body": "Talebiniz incelendi ve çözüldü, iyi çalışmalar.",
                             "created_at": created + timedelta(hours=rng.randint(1, 30))})
    for n, m in enumerate(messages, start=1):
        m["id"] = ID_OFFSET + n

    articles = [{"id": ID_OFFSET + n, "slug": slug, "title": title, "body": body, "kind": kind,
                 "status": ArticleStatus.PUBLISHED}
                for n, (slug, title, kind, body) in enumerate(_ARTICLES, start=1)]
    return SeedData(plans=plans, customers=customers, subscriptions=subscriptions,
                    tickets=tickets, messages=messages, articles=articles)
