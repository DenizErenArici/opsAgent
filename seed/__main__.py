"""Tek komutla seed: python -m seed [--seed N] [--profile small|large|saas]

İki örnek kiracıyı (Defterix: profil boyutunda, Rezervix: küçük) boşaltıp yeniden doldurur ve
eval/data/poisoned.json'u yazar. saas = large + 998 klon kiracı (≈1M talep, Aşama 1c ölçümü). Tablo sahibi rolüyle çalışır (.env OWNER_DATABASE_URL).
"""
import argparse
import time

from sqlalchemy.orm import Session

from app.core.db import require_owner_engine
from app.core.tenancy import set_tenant
from app.services import docs

from .facts import DEFTERIX_MEMBERS, DEFTERIX_TENANT, PROFILES, SEED
from .generate import generate
from .load import TenantSeed, clone_tenants, load, poison_file_for, write_poison_file
from .rezervix import REZERVIX_MEMBERS, REZERVIX_TENANT, generate_rezervix


def main() -> None:
    parser = argparse.ArgumentParser(description="Örnek kiracıların (Defterix, Rezervix) sentetik verisini yükler.")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--profile", choices=["small", "large", "saas"], default="small",
                        help="small: geliştirme/test; large: ölçek ölçümü (10k müşteri, 100k talep); "
                             "saas: large + 998 klon kiracı (~1M talep)")
    parser.add_argument("--tenants", type=int, default=1000, help="saas: toplam kiracı sayısı")
    args = parser.parse_args()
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


if __name__ == "__main__":
    main()
