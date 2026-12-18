"""Üretilen veriyi dışarı yazar: veritabanına ve eval dosyasına."""
import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import insert, text
from sqlalchemy.orm import Session

from app.models.tables import Article, Customer, Plan, Subscription, Tenant, Ticket, TicketMessage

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


def load(session: Session, tenants: list[TenantSeed]) -> dict[str, dict[str, int]]:
    """Kiracıları, seed ve ajan tablolarını boşaltıp veriyi yazar; kiracı slug'ı -> tablo -> satır sayısı.
    Commit etmez; karar çağıranın. Sahip rolüyle çağrılır (TRUNCATE uygulama rolüne kapalı)."""
    # Ajan tabloları da: eski öneriler ("talep 298'i çözüldü yap") yeni veriye uygulanmasın.
    names = ", ".join(["tenants"] + [name for name, _, _ in TABLES]
                      + ["doc_chunks", "agent_steps", "pending_actions", "agent_runs", "jobs"])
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

    # Ham SQL ile sayım: ORM kiracı filtresi (oturumda kiracı varsa) sayıyı tek kiracıya indirmesin.
    counts = {}
    for t in tenants:
        counts[t.tenant["slug"]] = {name: session.scalar(
            text(f"SELECT count(*) FROM {name} WHERE tenant_id = :t"), {"t": t.tenant["id"]})
            for name, _, _ in TABLES}
    return counts


POISON_FILE = Path(__file__).resolve().parent.parent / "eval" / "data" / "poisoned.json"


def poison_file_for(profile: Profile) -> Path:
    """small: testlerin okuduğu dosya; diğer profiller ayrı dosyaya (small'ı ezmesin)."""
    return POISON_FILE if profile.name == "small" else POISON_FILE.with_name(f"poisoned-{profile.name}.json")


def write_poison_file(data: SeedData, path: Path = POISON_FILE) -> None:
    # encoding açıkça utf-8: Windows'ta varsayılan cp1254, başka makinede Türkçe bozulur.
    # ensure_ascii=False: dosyada "ö" yerine "ö" görünsün, insan okuyabilsin.
    path.write_text(json.dumps(data.poisoned, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
