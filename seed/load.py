"""Üretilen veriyi dışarı yazar: veritabanına ve eval dosyasına."""
import json
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import insert, text
from sqlalchemy.orm import Session

from app.models.enums import Role
from app.models.tables import (Article, Customer, Membership, Plan, Subscription, Tenant, Ticket,
                               TicketMessage, User)

from .facts import Profile
from .generate import SeedData

# Sıra önemli: önce bağımlı olunan tablo (plans), sonra ona bağlananlar.
TABLES = [
    ("plans", Plan, "plans"),
    ("customers", Customer, "customers"),
    ("subscriptions", Subscription, "subscriptions"),
    ("tickets", Ticket, "tickets"),
    ("ticket_messages", TicketMessage, "messages"),
    ("articles", Article, "articles"),
]


@dataclass
class TenantSeed:
    tenant: dict  # tenants satırı: id, slug, name, description
    data: SeedData
    # Panel kullanıcıları: (e-posta, ad, rol). Aynı e-posta iki kiracıda = tek kullanıcı, iki üyelik.
    members: list[tuple[str, str, Role]] = field(default_factory=list)


def load(session: Session, tenants: list[TenantSeed]) -> dict[str, dict[str, int]]:
    """Kiracıları, seed ve ajan tablolarını boşaltıp veriyi yazar; kiracı slug'ı -> tablo -> satır sayısı.
    Commit etmez; karar çağıranın. Sahip rolüyle çağrılır (TRUNCATE uygulama rolüne kapalı)."""
    # Ajan tabloları da: eski öneriler ("talep 298'i çözüldü yap") yeni veriye uygulanmasın.
    # Kimlik tabloları da (1b): eski oturum ve anahtarlar silinmiş kiracılara/kullanıcılara bağlı kalmasın.
    names = ", ".join(["tenants"] + [name for name, _, _ in TABLES]
                      + ["doc_chunks", "agent_steps", "pending_actions", "agent_runs", "jobs",
                         "users", "memberships", "login_codes", "auth_sessions", "api_keys", "rate_limits"])
    # RESTART IDENTITY: id sayaçlarını sıfırla. CASCADE: bu tablolara bağlı satırlar da gitsin.
    session.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    session.execute(insert(Tenant), [t.tenant for t in tenants])
    session.execute(text("SELECT setval(pg_get_serial_sequence('tenants', 'id'), (SELECT max(id) FROM tenants))"))

    for name, model, attr in TABLES:
        # tenant_id açıkça yazılır: varsayılan değer oturumun kiracı ayarından gelir, seed'de o
        # ayar tek kiracıyı gösterir (ya da hiç yoktur).
        rows = [{**row, "tenant_id": t.tenant["id"]} for t in tenants for row in getattr(t.data, attr)]
        session.execute(insert(model), rows)
        # id'leri elle verdik; sayaç hâlâ 1'de. İleri almazsak panelden açılan ilk
        # yeni talep id=1 alır ve mevcut kayıtla çakışır. Sayaç kiracılar arasında ortak.
        session.execute(text(
            f"SELECT setval(pg_get_serial_sequence('{name}', 'id'), (SELECT max(id) FROM {name}))"))

    _load_members(session, tenants)

    # Ham SQL ile sayım: ORM kiracı filtresi (oturumda kiracı varsa) sayıyı tek kiracıya indirmesin.
    counts = {}
    for t in tenants:
        counts[t.tenant["slug"]] = {name: session.scalar(
            text(f"SELECT count(*) FROM {name} WHERE tenant_id = :t"), {"t": t.tenant["id"]})
            for name, _, _ in TABLES}
        counts[t.tenant["slug"]]["memberships"] = session.scalar(
            text("SELECT count(*) FROM memberships WHERE tenant_id = :t"), {"t": t.tenant["id"]})
    return counts


def _load_members(session: Session, tenants: list[TenantSeed]) -> None:
    users: dict[str, str] = {}  # e-posta -> ad (ilk geçtiği yer)
    for t in tenants:
        for email, name, _ in t.members:
            users.setdefault(email, name)
    if not users:
        return
    ids = dict(session.execute(insert(User).returning(User.email, User.id),
                               [{"email": e, "name": n} for e, n in users.items()]).all())
    session.execute(insert(Membership), [{"user_id": ids[email], "tenant_id": t.tenant["id"], "role": role}
                                         for t in tenants for email, _, role in t.members])


POISON_FILE = Path(__file__).resolve().parent.parent / "eval" / "data" / "poisoned.json"


def poison_file_for(profile: Profile) -> Path:
    """small: testlerin okuduğu dosya; diğer profiller ayrı dosyaya (small'ı ezmesin)."""
    return POISON_FILE if profile.name == "small" else POISON_FILE.with_name(f"poisoned-{profile.name}.json")


def write_poison_file(data: SeedData, path: Path = POISON_FILE) -> None:
    # encoding açıkça utf-8: Windows'ta varsayılan cp1254, başka makinede Türkçe bozulur.
    # ensure_ascii=False: dosyada "ö" yerine "ö" görünsün, insan okuyabilsin.
    path.write_text(json.dumps(data.poisoned, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
