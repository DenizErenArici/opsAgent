"""Eval kiracısı (eval/tenant.py): widget injection eval'i gerçek şirketin paneline test talebi düşürmesin."""
import pytest
from sqlalchemy import text


@pytest.fixture
def owner(db):
    # db fixture'ı uygulama rolüne geçiyor (RLS altında); kopyalama sahip rolüyle çalışır. Transaction yine geri alınır.
    conn = db.connection()
    conn.execute(text("RESET ROLE"))
    return conn


def _n(conn, table, tenant, where=""):
    return conn.execute(text(f"SELECT count(*) FROM {table} WHERE tenant_id = :t {where}"), {"t": tenant}).scalar()


def test_clone_copies_reference_data_not_tickets(owner):
    from eval.tenant import clone
    # Test verisinde indeks yok: kaynağa bir parça (vektörüyle) ekle ki kopya karşılaştırılabilsin.
    owner.execute(text(
        "INSERT INTO doc_chunks (tenant_id, article_id, chunk_no, content, embedding, embedder, source_md5) "
        "SELECT 1, id, 1, body, :v, 'fake', 'x' FROM articles WHERE tenant_id = 1 ORDER BY id LIMIT 1"),
        {"v": "[" + ",".join(["0.5"] * 1024) + "]"})
    new = clone(owner, source="defterix", slug="eval-test", customers=3)
    name, desc = owner.execute(text("SELECT name, description FROM tenants WHERE id = :t"), {"t": new}).one()
    assert (name, desc) == owner.execute(text("SELECT name, description FROM tenants WHERE id = 1")).one()
    for table in ("plans", "articles", "doc_chunks"):
        assert _n(owner, table, new) == _n(owner, table, 1) > 0, table
    assert _n(owner, "customers", new) == 3
    assert _n(owner, "subscriptions", new, "AND ended_at IS NULL") > 0
    assert _n(owner, "tickets", new) == 0 and _n(owner, "memberships", new) == 0  # panelde kimse görmez
    # Abonelik yeni kiracının plan ve müşterisine bağlı (kaynağınkine değil).
    assert owner.execute(text(
        "SELECT count(*) FROM subscriptions s JOIN plans p ON p.id = s.plan_id JOIN customers c ON c.id = s.customer_id "
        "WHERE s.tenant_id = :t AND (p.tenant_id <> :t OR c.tenant_id <> :t)"), {"t": new}).scalar() == 0
    # Parçalar yeni kiracının makalelerine bağlı, vektörler aynı.
    assert owner.execute(text(
        "SELECT count(*) FROM doc_chunks d JOIN articles a ON a.id = d.article_id "
        "WHERE d.tenant_id = :t AND a.tenant_id <> :t"), {"t": new}).scalar() == 0
    same = owner.execute(text(
        "SELECT bool_and(n.embedding = o.embedding AND n.source_md5 = o.source_md5) FROM doc_chunks n "
        "JOIN articles na ON na.id = n.article_id JOIN articles oa ON oa.tenant_id = 1 AND oa.slug = na.slug "
        "JOIN doc_chunks o ON o.article_id = oa.id AND o.chunk_no = n.chunk_no WHERE n.tenant_id = :t"), {"t": new}).scalar()
    assert same is True


def test_clone_keeps_tenant_sequence_in_step(owner):
    # Elle id yazılırsa dizi geride kalır, sonraki kiracı açılışı çakışır (ilk sürümde böyleydi).
    from eval.tenant import clone
    new = clone(owner, source="defterix", slug="eval-test", customers=1)
    nxt = owner.execute(text("INSERT INTO tenants (slug, name, description) VALUES ('sonraki', 'S', '') RETURNING id")).scalar()
    assert nxt > new


def test_clone_refuses_existing_slug(owner):
    from eval.tenant import clone
    clone(owner, source="defterix", slug="eval-test", customers=1)
    with pytest.raises(ValueError, match="zaten var"):
        clone(owner, source="defterix", slug="eval-test", customers=1)
