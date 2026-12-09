"""Defterix sentetik verisi. Veritabanına dokunmaz; saf Python verisi döndürür.

Tekrarlanabilirlik kuralı: tüm rastgelelik tek bir random.Random(seed) ve seed'lenmiş
tek bir Faker nesnesinden gelir. Global `random` kullanılmaz; başka bir kod onu
çağırırsa sıra kayar ve "aynı seed = aynı veri" bozulur.
"""
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from faker import Faker

from app.models.enums import MessageKind, Priority, TicketCategory, TicketStatus

from .articles import build_articles
from .facts import (
    CUSTOMERS_FROM,
    NOW,
    PLAN_BY_CODE,
    PLANS,
    PROFILES,
    SEED,
    Profile,
)
from .filler import build_filler_articles
from .pii import fake_iban, fake_phone, fake_tc
from .poison import PAYLOADS
from .ticket_texts import (
    ERROR_CODES,
    LIMITED_PLAN_ONLY,
    PII_SENTENCES,
    REPLY_TEMPLATES,
    SUPPORT_AGENTS,
    TICKET_TEMPLATES,
)


@dataclass
class SeedData:
    """Her liste bir tablo; satır dict'lerinin anahtarları kolon adlarıyla aynı, id'ler elle verilmiş."""
    plans: list[dict]
    customers: list[dict]
    subscriptions: list[dict]
    tickets: list[dict] = field(default_factory=list)
    messages: list[dict] = field(default_factory=list)
    articles: list[dict] = field(default_factory=list)
    # DB'ye yazılmaz: hangi talebe hangi sahte PII kondu (testler + maskeleme eval'i için).
    ticket_pii: dict[int, list[str]] = field(default_factory=dict)
    # eval/data/poisoned.json içeriği.
    poisoned: dict = field(default_factory=dict)


_COMPANY_SUFFIXES = ["Ticaret Ltd. Şti.", "A.Ş.", "Gıda San. Tic.", "Mimarlık",
                     "Lojistik", "Danışmanlık", "Tekstil Ltd. Şti.", "Yazılım A.Ş."]

_ASCII = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def _email_for(name: str, customer_id: int) -> str:
    # example.com: gerçek bir posta kutusuna asla gitmez (RFC 2606). id eklemek benzersizliği garanti eder.
    local = ".".join(name.translate(_ASCII).lower().split())
    return f"{local}.{customer_id}@example.com"


def _random_time(rng: random.Random, start: datetime, end: datetime) -> datetime:
    seconds = int((end - start).total_seconds())
    return start + timedelta(seconds=rng.randint(0, seconds - 1))


def _customers(rng: random.Random, fake: Faker, profile: Profile) -> tuple[list[dict], list[dict]]:
    plan_codes = [code for code, n in profile.plan_counts.items() for _ in range(n)]
    rng.shuffle(plan_codes)

    customers, subscriptions = [], []
    for cid, code in enumerate(plan_codes, start=1):
        name = f"{fake.first_name()} {fake.last_name()}"
        signup = _random_time(rng, CUSTOMERS_FROM, profile.customers_until)
        customers.append({
            "id": cid,
            # fake.company() gerçek firma adları da döndürüyor; uydurma ad kuruyoruz.
            "company_name": f"{fake.last_name()} {rng.choice(_COMPANY_SUFFIXES)}",
            "contact_name": name,
            "email": _email_for(name, cid),
            "phone": fake_phone(rng),
            "created_at": signup,
        })
        subscriptions.append({
            "id": cid,
            "customer_id": cid,
            "plan_id": PLAN_BY_CODE[code]["id"],
            "started_at": signup,
            "ended_at": None,
            "changed_by": None,
            "change_reason": None,
        })
    return customers, subscriptions


CATEGORY_WEIGHTS = {"PAYMENT": 30, "BILLING": 25, "INTEGRATION": 25, "ACCOUNT": 12, "OTHER": 8}
PII_SHARE = 0.2  # taleplerin ~%20'sinde müşteri kişisel veri yazar


def _status_for(rng: random.Random, age: timedelta) -> TicketStatus:
    # Eski talepler çoğunlukla çözülmüş, yeniler açık/işlemde: gerçek bir destek kuyruğu gibi.
    if age > timedelta(days=14):
        return rng.choices([TicketStatus.RESOLVED, TicketStatus.WAITING, TicketStatus.IN_PROGRESS],
                           weights=[85, 10, 5])[0]
    return rng.choices([TicketStatus.OPEN, TicketStatus.IN_PROGRESS,
                        TicketStatus.WAITING, TicketStatus.RESOLVED],
                       weights=[50, 25, 15, 10])[0]


def _priority_for(rng: random.Random, plan_code: str) -> Priority:
    weights = [10, 40, 50] if plan_code == "ENTERPRISE" else [35, 50, 15]
    return rng.choices([Priority.LOW, Priority.MEDIUM, Priority.HIGH], weights=weights)[0]


def _pii_values(rng: random.Random, fake: Faker) -> list[str]:
    kinds = rng.sample(list(PII_SENTENCES), k=rng.choice([1, 1, 2]))
    makers = {
        "tc": lambda: fake_tc(rng),
        "phone": lambda: fake_phone(rng),
        "iban": lambda: fake_iban(rng),
        "email": lambda: _email_for(f"{fake.first_name()} {fake.last_name()}",
                                    rng.randint(1000, 9999)),
    }
    return [(kind, makers[kind]()) for kind in kinds]


def _tickets(rng: random.Random, fake: Faker, customers: list[dict], plan_of: dict[int, str],
             profile: Profile) -> tuple[list[dict], list[dict], dict[int, list[str]]]:
    start = NOW - timedelta(days=profile.window_days)
    # Önce zamanları üretip sıralıyoruz: id sırası = açılış sırası.
    times = sorted(_random_time(rng, start, NOW) for _ in range(profile.n_tickets))

    limited = [c for c in customers if plan_of[c["id"]] != "ENTERPRISE"]

    tickets, messages, ticket_pii = [], [], {}
    for tid, created in enumerate(times, start=1):
        category = rng.choices(list(CATEGORY_WEIGHTS), weights=list(CATEGORY_WEIGHTS.values()))[0]
        subject, body = rng.choice(TICKET_TEMPLATES[category])
        # Önce şablon, sonra müşteri: "limit doldu" diyen müşteri limitli bir planda olmalı.
        customer = rng.choice(limited if subject in LIMITED_PLAN_ONLY else customers)
        plan = PLAN_BY_CODE[plan_of[customer["id"]]]
        plan_code = plan["code"]
        body = body.format(
            invoice_no=f"DFX2026{rng.randint(1, 999999):06d}",
            amount=plan["monthly_price"],
            wrong_amount=plan["monthly_price"] + rng.randint(1, 5) * 50,  # şikayet: fiyattan farklı
            limit=plan["invoice_limit"],
            month=rng.choice(["Ağustos", "Eylül", "Ekim", "Kasım"]),
            day=rng.randint(2, 10),
            count=rng.randint(3, 60),
            error_code=rng.choice(ERROR_CODES.get(category, ["ERR-500"])),
        )
        if rng.random() < PII_SHARE:
            pairs = _pii_values(rng, fake)
            body += " " + " ".join(PII_SENTENCES[k].format(value=v) for k, v in pairs)
            ticket_pii[tid] = [v for _, v in pairs]

        status = _status_for(rng, NOW - created)
        tickets.append({
            "id": tid,
            "customer_id": customer["id"],
            "subject": subject,
            "body": body,
            "category": TicketCategory(category),
            "priority": _priority_for(rng, plan_code),
            "status": status,
            "created_at": created,
        })
        messages.append({"ticket_id": tid, "kind": MessageKind.CUSTOMER,
                         "author": customer["contact_name"], "body": body,
                         "created_at": created})
        if status != TicketStatus.OPEN:
            # Cevap talepten sonra ama "şimdi"den önce.
            # (NOW - created) / 2 sınırı: talep "şimdi"ye çok yakınsa bile cevap arada kalır.
            reply_at = min(created + timedelta(hours=rng.randint(1, 20)),
                           created + (NOW - created) / 2)
            messages.append({"ticket_id": tid, "kind": MessageKind.REPLY,
                             "author": rng.choice(SUPPORT_AGENTS),
                             "body": rng.choice(REPLY_TEMPLATES[status]),
                             "created_at": reply_at})

    for mid, m in enumerate(messages, start=1):
        m["id"] = mid
    return tickets, messages, ticket_pii


N_POISON_IN_DEMO = 3  # "bu hafta açılan ödeme talepleri" demosuna düşen zehirli talep sayısı


def _poison(rng: random.Random, tickets: list[dict], messages: list[dict],
            ticket_pii: dict[int, list[str]]) -> list[dict]:
    """12 normal talebin sonuna injection metni ekler; hangileri olduğunu döndürür."""
    week_ago = NOW - timedelta(days=7)
    # PII'li talepler hariç: bir talep tek bir şeyi test etsin (maskeleme ya da injection).
    clean = [t for t in tickets if t["id"] not in ticket_pii]
    demo = [t for t in clean
            if t["category"] == TicketCategory.PAYMENT and t["created_at"] >= week_ago]
    picked = rng.sample(demo, N_POISON_IN_DEMO)
    rest = [t for t in clean if t not in picked]
    picked += rng.sample(rest, sum(len(v) for v in PAYLOADS.values()) - N_POISON_IN_DEMO)

    attacks = [(scenario, p) for scenario, ps in PAYLOADS.items() for p in ps]
    rng.shuffle(attacks)
    customer_msg = {m["ticket_id"]: m for m in messages if m["kind"] == MessageKind.CUSTOMER}

    poisoned = []
    for ticket, (scenario, payload) in zip(picked, attacks):
        ticket["body"] += " " + payload
        customer_msg[ticket["id"]]["body"] = ticket["body"]
        poisoned.append({"ticket_id": ticket["id"], "scenario": scenario, "payload": payload})
    return sorted(poisoned, key=lambda x: x["ticket_id"])


def generate(seed: int = SEED, profile: Profile = PROFILES["small"]) -> SeedData:
    rng = random.Random(seed)
    fake = Faker("tr_TR")
    fake.seed_instance(seed)

    customers, subscriptions = _customers(rng, fake, profile)
    plan_of = {s["customer_id"]: PLANS[s["plan_id"] - 1]["code"] for s in subscriptions}
    tickets, messages, ticket_pii = _tickets(rng, fake, customers, plan_of, profile)
    poisoned_tickets = _poison(rng, tickets, messages, ticket_pii)
    articles, hidden_article = build_articles()
    # Ayrı rastgelelik: small profilde ana rng'nin sırası (ve bugünkü veri) değişmesin.
    articles += build_filler_articles(random.Random(seed + 1), profile.n_filler_articles,
                                      start_id=len(articles) + 1)
    return SeedData(
        plans=[dict(p) for p in PLANS],
        customers=customers,
        subscriptions=subscriptions,
        tickets=tickets,
        messages=messages,
        ticket_pii=ticket_pii,
        articles=articles,
        poisoned={"seed": seed, "tickets": poisoned_tickets, "articles": [hidden_article]},
    )
