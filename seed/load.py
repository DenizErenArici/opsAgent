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


# ---------- SaaS ölçek profili (Aşama 1c Task 6) ----------

TENANT_ID_STRIDE = 1_000_000  # kiracı k'nın id'leri k * 1M'den başlar (Rezervix: 2 -> 1M ofseti ayrı, çakışmaz)
INT4_MAX = 2**31 - 1


def _shift(row: dict, offset: int) -> dict:
    return {k: (v + offset if (k == "id" or k.endswith("_id")) and v is not None else v) for k, v in row.items()}


def clone_tenants(session: Session, template: SeedData, tenant_ids: list[int], chunk_source_tenant: int = 1) -> None:
    """Şablonu her kiracıya kopyalar (sahip rolüyle; commit etmez).

    shortcut: klonlar aynı metin ve dağılımda; gerçek kiracılar çarpık, aşama 6 kayıt akışıyla gerçek dağılım ölçülür.
    - Yazma COPY ile, kiracı kiracı (bellekte tek kiracı).
    - Doküman parçaları embedding hesaplanmadan chunk_source_tenant'ın aynı slug'lı makalelerinden kopyalanır
      (GPU yok); şablon makaleleri o kiracıda olmalı.
    """
    max_id = max(r["id"] for _, _, attr in TABLES for r in getattr(template, attr))
    if tenant_ids and max(tenant_ids) * TENANT_ID_STRIDE + max_id > INT4_MAX:
        raise ValueError(f"id int4 sınırını aşar: en fazla kiracı {(INT4_MAX - max_id) // TENANT_ID_STRIDE}")
    source_slugs = set(session.scalars(text("SELECT slug FROM articles WHERE tenant_id = :t"),
                                       {"t": chunk_source_tenant}))
    missing = {a["slug"] for a in template.articles} - source_slugs
    if missing:
        raise ValueError(f"Şablon makaleleri kaynak kiracıda yok: {sorted(missing)[:5]}")

    session.execute(insert(Tenant), [{"id": t, "slug": f"kiraci-{t}", "name": f"Kiracı {t}",
                                      "description": "ölçek profili klon kiracısı"} for t in tenant_ids])
    raw = session.connection().connection  # psycopg bağlantısı (aynı transaction)
    for name, _, attr in TABLES:
        rows = getattr(template, attr)
        cols = list(dict.fromkeys(k for r in rows for k in r))  # satırlarda eksik anahtar olabilir
        with raw.cursor() as cur, cur.copy(f"COPY {name} (tenant_id, {', '.join(cols)}) FROM STDIN") as cp:
            for t in tenant_ids:
                for r in rows:
                    shifted = _shift(r, t * TENANT_ID_STRIDE)
                    cp.write_row([t, *(shifted.get(c) for c in cols)])
    for t in tenant_ids:
        session.execute(text("""
            INSERT INTO doc_chunks (tenant_id, article_id, chunk_no, content, embedding, tsv, embedder, source_md5)
            SELECT :t, a2.id, c.chunk_no, c.content, c.embedding, c.tsv, c.embedder, c.source_md5
            FROM doc_chunks c
            JOIN articles a1 ON a1.id = c.article_id
            JOIN articles a2 ON a2.tenant_id = :t AND a2.slug = a1.slug
            WHERE c.tenant_id = :src"""), {"t": t, "src": chunk_source_tenant})
    for name in ["tenants", *(n for n, _, _ in TABLES), "doc_chunks"]:
        session.execute(text(f"SELECT setval(pg_get_serial_sequence('{name}', 'id'), (SELECT max(id) FROM {name}))"))
