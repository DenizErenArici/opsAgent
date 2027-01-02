"""Tek komutla seed: python -m seed [--seed N] [--profile small|large|saas|demo-template] [--if-empty]

İki örnek kiracıyı (Defterix: profil boyutunda, Rezervix: küçük) boşaltıp yeniden doldurur ve
eval/data/poisoned.json'u yazar. saas = large + 998 klon kiracı (≈1M talep, Aşama 1c ölçümü).
demo-template = sadece demo şablonu (seed/demo_template.py); diğer kiracılara dokunmaz. Tablo sahibi rolüyle çalışır (.env OWNER_DATABASE_URL).
"""
import argparse
import time

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import require_owner_engine
from app.core.tenancy import set_tenant
from app.services import docs

from .facts import DEFTERIX_MEMBERS, DEFTERIX_TENANT, PROFILES, SEED
from .generate import generate
from .load import TenantSeed, clone_tenants, load, poison_file_for, write_poison_file
from .rezervix import REZERVIX_MEMBERS, REZERVIX_TENANT, generate_rezervix


def needed(s: Session, profile: str) -> bool:
    """--if-empty: seed tabloları boşaltır; docker compose her açılışta çalıştırınca var olan veri silinmesin.
    Kiracı satırına bakılmaz: migration boş veritabanına da Defterix'i ekler."""
    if profile == "demo-template":
        return not s.scalar(text("SELECT EXISTS (SELECT 1 FROM tenants WHERE kind = 'TEMPLATE')"))
    return not s.scalar(text("SELECT EXISTS (SELECT 1 FROM users) OR EXISTS (SELECT 1 FROM customers)"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Örnek kiracıların (Defterix, Rezervix) sentetik verisini yükler.")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--profile", choices=["small", "large", "saas", "demo-template"], default="small",
                        help="small: geliştirme/test; large: ölçek ölçümü (10k müşteri, 100k talep); "
                             "saas: large + 998 klon kiracı (~1M talep); demo-template: sadece demo şablonu")
    parser.add_argument("--tenants", type=int, default=1000, help="saas: toplam kiracı sayısı")
    parser.add_argument("--if-empty", action="store_true", help="veri varsa hiçbir şey yapma (docker compose)")
    args = parser.parse_args()
    if args.if_empty:
        with Session(require_owner_engine()) as session:
            if not needed(session, args.profile):
                print(f"Veri var, seed atlandı ({args.profile}).")
                return
    if args.profile == "demo-template":
        _demo_template(args.seed)
        return
    profile = PROFILES["large" if args.profile == "saas" else args.profile]

    started = time.perf_counter()
    data = generate(args.seed, profile)
    # Rezervix'in ilk müşterisi Defterix'in ilk müşterisiyle aynı e-postayı taşır (kiracı bazlı unique).
    tenants = [TenantSeed(DEFTERIX_TENANT, data, DEFTERIX_MEMBERS),
               TenantSeed(REZERVIX_TENANT, generate_rezervix(args.seed, data.customers[0]["email"]), REZERVIX_MEMBERS)]
    print(f"Üretildi ({profile.name}): {time.perf_counter() - started:.1f} sn", flush=True)
    with Session(require_owner_engine()) as session, session.begin():  # hata olursa hiçbir şey yazılmaz
        counts = load(session, tenants)
        print("Makaleler indeksleniyor (ilk seferde embedding modeli yüklenir)...", flush=True)
        for t in tenants:
            # Kiracı ayarı: ORM yalnız bu kiracının makalelerini okur, parçalar onun tenant_id'sini alır.
            set_tenant(session, t.tenant["id"])
            counts[t.tenant["slug"]]["doc_chunks"] = docs.reindex_all(session)
        if args.profile == "saas":
            clone_ids = list(range(3, args.tenants + 1))
            print(f"{len(clone_ids)} klon kiracı yazılıyor (COPY)...", flush=True)
            clone_tenants(session, generate(args.seed, PROFILES["tenant"]), clone_ids)
            counts["klonlar"] = {"kiracı": len(clone_ids)}
    write_poison_file(data, poison_file_for(profile))
    print(f"Toplam: {time.perf_counter() - started:.1f} sn")

    for slug, table_counts in counts.items():
        print(f"[{slug}]")
        for name, n in table_counts.items():
            print(f"  {name:16} {n}")
    print(f"zehirli talep    {len(data.poisoned['tickets'])} -> {poison_file_for(profile).name}")


def _demo_template(seed: int) -> None:
    from app.agent.mcp_client import list_tools

    from .demo_template import build

    started = time.perf_counter()
    with Session(require_owner_engine()) as session, session.begin():
        # Örnek ödeme sunucusu (python -m examples.billing_mcp --no-auth) kapalıysa şablon MCP'siz kurulur, uyarı yazar.
        tid = build(session, seed, fetch=list_tools)
        tables = ["plans", "customers", "subscriptions", "tickets", "ticket_messages", "articles", "doc_chunks",
                  "agent_runs", "agent_steps", "pending_actions", "mcp_servers", "mail_rules"]
        counts = {t: session.scalar(text(f"SELECT count(*) FROM {t} WHERE tenant_id = :t"), {"t": tid}) for t in tables}
    print(f"Demo şablonu (kiracı {tid}): {time.perf_counter() - started:.1f} sn")
    for name, n in counts.items():
        print(f"  {name:16} {n}")


if __name__ == "__main__":
    main()
