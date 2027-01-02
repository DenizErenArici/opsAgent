"""Seed'in veritabanına yüklenmesi. Postgres gerekir (docker compose up -d).

Her test tek bir transaction içinde çalışır ve sonunda geri alınır (rollback).
Postgres'te TRUNCATE de transaction içindedir, yani testler geliştirme verisini silmez.
"""
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.db import require_owner_engine
from app.core.tenancy import set_tenant
from app.models.enums import Priority, TicketCategory
from app.models.tables import Article, Customer, Ticket
from seed.facts import DEFTERIX_MEMBERS, DEFTERIX_TENANT
from seed.generate import generate
from seed.load import TenantSeed, load
from seed.rezervix import REZERVIX_MEMBERS, REZERVIX_TENANT, generate_rezervix

DEFTERIX = [TenantSeed(DEFTERIX_TENANT, generate(), DEFTERIX_MEMBERS)]
BOTH = DEFTERIX + [TenantSeed(REZERVIX_TENANT,
                               generate_rezervix(42, shared_email=DEFTERIX[0].data.customers[0]["email"]), REZERVIX_MEMBERS)]
data = DEFTERIX[0].data


@pytest.fixture
def session(postgres):  # postgres: conftest'te, bağlantı yoksa hızlı atlar
    # Seed sahip rolüyle yüklenir (TRUNCATE uygulama rolüne kapalı); kiracı 1 = Defterix.
    conn = require_owner_engine().connect()
    trans = conn.begin()
    s = Session(bind=conn)
    set_tenant(s, 1)
    yield s
    s.close()
    trans.rollback()
    conn.close()


def test_load_counts(session):
    counts = load(session, DEFTERIX)
    assert counts["defterix"] == {"plans": 3, "customers": 200, "subscriptions": 200, "tickets": 300,
                      "ticket_messages": len(data.messages), "articles": 35,
                                  "memberships": 5}


def test_if_empty_never_touches_existing_data(session):
    """docker compose her açılışta seed'i çağırır: veri varken çalışırsa kullanıcının verisi silinirdi."""
    from seed.__main__ import needed
    session.execute(text("TRUNCATE users, customers CASCADE"))
    assert needed(session, "small")  # migration'ın eklediği Defterix satırı "veri var" sayılmaz
    load(session, DEFTERIX)
    assert not needed(session, "small")
    session.execute(text("DELETE FROM tenants WHERE kind = 'TEMPLATE'"))
    assert needed(session, "demo-template")
    session.execute(text("INSERT INTO tenants (slug, name, description, kind) VALUES ('t', 'T', '', 'TEMPLATE')"))
    assert not needed(session, "demo-template")


def test_load_twice_same_counts(session):
    # İkinci çalıştırma unique hatası vermemeli: önce tablolar boşaltılır.
    assert load(session, DEFTERIX) == load(session, DEFTERIX)


def test_poisoned_ids_match_db(session):
    load(session, DEFTERIX)
    for x in data.poisoned["tickets"]:
        assert x["payload"] in session.get(Ticket, x["ticket_id"]).body


def test_new_ticket_after_seed_gets_fresh_id(session):
    # id'leri elle verdik; sequence ileri alınmazsa yeni kayıt id=1 ile çakışır.
    load(session, DEFTERIX)
    t = Ticket(customer_id=1, subject="yeni", body="x",
               category=TicketCategory.OTHER, priority=Priority.LOW)
    session.add(t)
    session.flush()
    assert t.id == 301


def test_db_values_roundtrip(session):
    load(session, DEFTERIX)
    c = session.get(Customer, 1)
    assert c.email == data.customers[0]["email"]
    assert c.created_at == data.customers[0]["created_at"]
    published = session.scalar(
        select(func.count()).select_from(Article).where(Article.status == "PUBLISHED"))
    assert published == 32


def test_seed_clears_agent_tables(session):
    # Bulgu 7: yeniden seed eski önerileri silmeli; yoksa yeni veriye uygulanabilirler.
    from app.models.tables import AgentRun, PendingAction

    load(session, DEFTERIX)
    run = AgentRun(question="eski", model="test")
    session.add(run)
    session.flush()
    session.add(PendingAction(run_id=run.id, tool_name="update_ticket_status",
                              args={"ticket_id": 1, "status": "RESOLVED"}, reason="eski öneri"))
    session.flush()
    load(session, DEFTERIX)
    assert session.scalar(select(func.count()).select_from(PendingAction)) == 0
    assert session.scalar(select(func.count()).select_from(AgentRun)) == 0


def test_seed_clears_job_queue(session):
    # Review 2: seed'den önce kuyruğa girmiş işler yeni veride silinmiş run'ları aramasın.
    from app.models.tables import Job
    from app.services import jobs

    load(session, DEFTERIX)
    jobs.enqueue(session, "agent_run", {"run_id": "00000000-0000-0000-0000-000000000000"})
    load(session, DEFTERIX)
    assert session.scalar(select(func.count()).select_from(Job)) == 0


def _by_tenant(session, table):
    # Ham SQL: ORM kiracı filtresi (oturum kiracı 1'de) devreye girmesin; sahip rolü RLS'e takılmaz.
    return dict(session.execute(text(f"SELECT tenant_id, count(*) FROM {table} GROUP BY tenant_id")).all())


def test_two_tenants_counts(session):
    counts = load(session, BOTH)
    assert counts["defterix"]["plans"] == 3 and counts["rezervix"]["plans"] == 3
    assert {k: counts["rezervix"][k] for k in ("customers", "tickets", "articles")} == \
        {"customers": 20, "tickets": 40, "articles": 6}


def test_load_writes_tenant_id_per_row(session):
    load(session, BOTH)
    for table in ("plans", "customers", "subscriptions", "tickets", "ticket_messages", "articles"):
        assert _by_tenant(session, table) == {1: len(getattr(data, "messages" if table == "ticket_messages" else table)),
                                              2: len(getattr(BOTH[1].data, "messages" if table == "ticket_messages" else table))}


def test_same_email_in_two_tenants(session):
    load(session, BOTH)
    shared = session.execute(text(
        "SELECT email FROM customers GROUP BY email HAVING count(DISTINCT tenant_id) = 2")).scalars().all()
    assert len(shared) == 1


def test_rezervix_cancel_policy_article(session):
    load(session, BOTH)
    body = session.scalar(text("SELECT body FROM articles WHERE tenant_id = 2 AND title = 'İptal Politikası'"))
    assert "24 saat" in body


def test_tenants_table_rewritten(session):
    load(session, BOTH)
    rows = session.execute(text("SELECT id, slug FROM tenants ORDER BY id")).all()
    assert [tuple(r) for r in rows] == [(1, "defterix"), (2, "rezervix")]


def test_new_tenant_after_seed_gets_fresh_id(session):
    load(session, BOTH)
    new_id = session.scalar(text("INSERT INTO tenants (slug, name, description) VALUES ('yeni', 'Yeni', 'x') RETURNING id"))
    assert new_id == 3


def test_seed_users_and_memberships(session):
    load(session, BOTH)
    rows = session.execute(text(
        "SELECT u.email, m.tenant_id, m.role FROM memberships m JOIN users u ON u.id = m.user_id")).all()
    by_email = {}
    for email, tenant, role in rows:
        by_email.setdefault(email, set()).add((tenant, role))
    assert by_email["danisman@example.com"] == {(1, "AGENT"), (2, "VIEWER")}
    assert {role for t, role in sum(map(list, by_email.values()), []) if t == 1} >= {"OWNER", "APPROVER", "AGENT", "VIEWER"}
    assert session.scalar(text("SELECT count(*) FROM users WHERE email = 'danisman@example.com'")) == 1


def test_clone_tenants(db, as_owner):
    """SaaS ölçek profili (1c Task 6): klonlar COPY ile, id'ler kiracı ofsetli, embedding kopya."""
    from seed.facts import PROFILES
    from seed.load import clone_tenants

    template = generate(7, PROFILES["tenant"])
    with as_owner() as s:
        art = s.scalar(text("SELECT id FROM articles WHERE tenant_id = 1 AND status = 'PUBLISHED' ORDER BY id LIMIT 1"))
        s.execute(text("INSERT INTO doc_chunks (tenant_id, article_id, chunk_no, content, embedding, embedder, source_md5) "
                       "VALUES (1, :a, 1, 'parça', array_fill(0.5, ARRAY[1024])::vector, 'test', 'md5')"), {"a": art})
        clone_tenants(s, template, [3, 4])
        for t in (3, 4):
            n = {tbl: s.scalar(text(f"SELECT count(*) FROM {tbl} WHERE tenant_id = :t"), {"t": t})
                 for tbl in ("customers", "tickets", "ticket_messages", "articles")}
            assert n == {"customers": 90, "tickets": 900, "ticket_messages": len(template.messages), "articles": 35}
        assert s.scalar(text("SELECT min(id) FROM tickets WHERE tenant_id = 3")) == 3_000_001
        assert s.scalar(text("SELECT slug FROM tenants WHERE id = 4")) == "kiraci-4"
        copied = s.scalar(text("SELECT embedding = array_fill(0.5, ARRAY[1024])::vector FROM doc_chunks "
                               "WHERE tenant_id = 3"))
        assert copied is True
        # Sequence klonların üstünde: yeni talep çakışmaz.
        assert s.scalar(text("SELECT nextval(pg_get_serial_sequence('tickets', 'id'))")) > 4_000_000
    set_tenant(db, 3)
    assert db.scalar(text("SELECT count(*) FROM tickets")) == 900  # uygulama rolü + RLS: sadece kendi
    set_tenant(db, 1)


def test_clone_rejects_int4_overflow(db, as_owner):
    from seed.facts import PROFILES
    from seed.load import clone_tenants
    with as_owner() as s, pytest.raises(ValueError, match="int4"):
        clone_tenants(s, generate(7, PROFILES["tenant"]), [2200])
