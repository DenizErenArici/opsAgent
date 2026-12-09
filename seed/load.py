"""Üretilen veriyi dışarı yazar: veritabanına ve eval dosyasına."""
import json
from pathlib import Path

from sqlalchemy import func, insert, select, text
from sqlalchemy.orm import Session

from app.models.tables import Article, Customer, Plan, Subscription, Ticket, TicketMessage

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


def load(session: Session, data: SeedData) -> dict[str, int]:
    """Seed ve ajan tablolarını boşaltıp veriyi yazar. Commit etmez; karar çağıranın."""
    # Ajan tabloları da: eski öneriler ("talep 298'i çözüldü yap") yeni veriye uygulanmasın.
    names = ", ".join([name for name, _, _ in TABLES] + ["agent_steps", "pending_actions", "agent_runs", "jobs"])
    # RESTART IDENTITY: id sayaçlarını sıfırla. CASCADE: bu tablolara bağlı satırlar da gitsin.
    session.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))

    counts = {}
    for name, model, attr in TABLES:
        session.execute(insert(model), getattr(data, attr))
        # id'leri elle verdik; sayaç hâlâ 1'de. İleri almazsak panelden açılan ilk
        # yeni talep id=1 alır ve mevcut kayıtla çakışır.
        session.execute(text(
            f"SELECT setval(pg_get_serial_sequence('{name}', 'id'), (SELECT max(id) FROM {name}))"))
        counts[name] = session.scalar(select(func.count()).select_from(model))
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
