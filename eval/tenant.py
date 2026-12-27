"""Eval kiracısı: widget injection eval'i (eval/widget_injection.py) gerçek şirketin onay kuyruğuna test
talebi düşürmesin diye ayrı bir kiracıda koşar (27 Aralık; önce Defterix'te koşuyordu, kalıntı elle silindi).

    python -m eval.tenant [--source defterix] [--slug eval] [--customers 10]

Kaynak kiracının planları, ilk N müşterisi + aktif abonelikleri, makaleleri ve arama indeksi (vektörler dahil,
yeniden embedding yok) kopyalanır. Talep, run, üyelik kopyalanmaz: panelde kimse görmez, sonuç rapor dosyasında.
Ad ve açıklama kaynakla aynı: ajanın istemindeki şirket satırı (agent_runs.company_line) değişmesin, ölçüm
Defterix'tekiyle kıyaslanabilsin. Fark: müşterilerin geçmiş talebi yok (tekrar birleştirme devreye girmez).
`python -m seed` kiracıları sıfırlar; ondan sonra bu komut yeniden çalıştırılır.
Sahip rolüyle (OWNER_DATABASE_URL) çalışır: iki kiracı arasında kopyalama RLS'in bilerek dışında.
"""
import argparse

from sqlalchemy import Connection, text

from app.core.db import require_owner_engine


def clone(conn: Connection, *, source: str, slug: str, customers: int) -> int:
    """Yeni kiracının id'si. Çağıranın transaction'ında; slug varsa ValueError (üzerine yazmaz)."""
    if conn.execute(text("SELECT 1 FROM tenants WHERE slug = :s"), {"s": slug}).first():
        raise ValueError(f"'{slug}' kiracısı zaten var.")
    src = conn.execute(text("SELECT id FROM tenants WHERE slug = :s"), {"s": source}).scalar()
    if src is None:
        raise ValueError(f"Kaynak kiracı yok: {source}")
    # id diziden: seed yükledikten sonra diziyi en büyük id'ye ayarlıyor (seed/load.py).
    new = conn.execute(text(
        "INSERT INTO tenants (slug, name, description) "
        "SELECT :slug, name, description FROM tenants WHERE id = :src RETURNING id"),
        {"slug": slug, "src": src}).scalar()
    p = {"src": src, "new": new, "n": customers}
    conn.execute(text(
        "INSERT INTO plans (tenant_id, code, name, monthly_price, invoice_limit, user_limit, perks) "
        "SELECT :new, code, name, monthly_price, invoice_limit, user_limit, perks FROM plans WHERE tenant_id = :src"), p)
    conn.execute(text(
        "INSERT INTO customers (tenant_id, company_name, contact_name, email, phone, created_at) "
        "SELECT :new, company_name, contact_name, email, phone, created_at FROM customers "
        "WHERE tenant_id = :src ORDER BY id LIMIT :n"), p)
    # Eşleme doğal anahtarla: müşteri e-postası, plan kodu, makale slug'ı (kiracı içinde tek; unique kısıtları var).
    conn.execute(text(
        "INSERT INTO subscriptions (tenant_id, customer_id, plan_id, started_at, ended_at, changed_by, change_reason) "
        "SELECT :new, nc.id, np.id, s.started_at, s.ended_at, s.changed_by, s.change_reason FROM subscriptions s "
        "JOIN customers oc ON oc.id = s.customer_id JOIN customers nc ON nc.tenant_id = :new AND nc.email = oc.email "
        "JOIN plans op ON op.id = s.plan_id JOIN plans np ON np.tenant_id = :new AND np.code = op.code "
        "WHERE s.tenant_id = :src AND s.ended_at IS NULL"), p)
    conn.execute(text(
        "INSERT INTO articles (tenant_id, slug, title, body, kind, status, source, source_url, updated_at) "
        "SELECT :new, slug, title, body, kind, status, source, source_url, updated_at FROM articles WHERE tenant_id = :src"), p)
    conn.execute(text(
        "INSERT INTO doc_chunks (tenant_id, article_id, chunk_no, content, embedding, tsv, embedder, source_md5) "
        "SELECT :new, na.id, d.chunk_no, d.content, d.embedding, d.tsv, d.embedder, d.source_md5 FROM doc_chunks d "
        "JOIN articles oa ON oa.id = d.article_id JOIN articles na ON na.tenant_id = :new AND na.slug = oa.slug "
        "WHERE d.tenant_id = :src"), p)
    return new


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default="defterix")
    ap.add_argument("--slug", default="eval")
    ap.add_argument("--customers", type=int, default=10)
    a = ap.parse_args()
    with require_owner_engine().begin() as conn:
        new = clone(conn, source=a.source, slug=a.slug, customers=a.customers)
        counts = {t: conn.execute(text(f"SELECT count(*) FROM {t} WHERE tenant_id = :t"), {"t": new}).scalar()
                  for t in ("plans", "customers", "subscriptions", "articles", "doc_chunks")}
    print(f"'{a.slug}' kiracısı (id {new}) {a.source} kaynağından kopyalandı: {counts}")


if __name__ == "__main__":
    main()
