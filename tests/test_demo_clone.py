"""Aşama 6a Task 3: demo şablonu, kopya (clone_demo_tenant) ve silme (purge_demo_tenants)."""
import threading
from datetime import datetime, timezone

import pytest
from sqlalchemy import select, text

from app.core.errors import ServiceUnavailableError
from app.core.tenancy import set_tenant
from app.models.tables import Ticket
from app.services import tenant_fns

COPIED = ["plans", "customers", "subscriptions", "tickets", "ticket_messages", "articles", "doc_chunks",
          "agent_runs", "agent_steps", "pending_actions"]


def _count(s, table, tenant):
    return s.scalar(text(f"SELECT count(*) FROM {table} WHERE tenant_id = :t"), {"t": tenant})


@pytest.fixture
def template(db, as_owner):
    from seed.demo_template import build
    with as_owner() as s:
        tid = build(s)
    set_tenant(db, 1)  # build kiracı ayarını şablona çevirir; test yine Defterix olarak sürer
    return tid


def _clone(db, email="demo-test1@demo.invalid", p_max=50):
    return tenant_fns.call(db, "clone_demo_tenant", p_email=email, p_max=p_max)


def test_build_template_small_and_replaces(as_owner, template):
    from seed.demo_template import build
    with as_owner() as s:
        assert s.scalar(text("SELECT kind FROM tenants WHERE id = :t"), {"t": template}) == "TEMPLATE"
        for table in COPIED:
            assert _count(s, table, template) > 0, table
        assert _count(s, "agent_runs", template) == 2
        assert _count(s, "memberships", template) == 0  # şablonun üyesi yok
        again = build(s)
        assert s.scalar(text("SELECT count(*) FROM tenants WHERE kind = 'TEMPLATE'")) == 1 and again != template


def test_clone_copies_counts(db, as_owner, template):
    tid, _ = _clone(db)
    with as_owner() as s:
        for table in COPIED:
            assert _count(s, table, tid) == _count(s, table, template), table
        assert s.execute(text("SELECT kind, name FROM tenants WHERE id = :t"), {"t": tid}).one() == \
            ("DEMO", s.scalar(text("SELECT name FROM tenants WHERE id = :t"), {"t": template}))
        assert s.execute(text("SELECT u.email, m.role FROM memberships m JOIN users u ON u.id = m.user_id "
                              "WHERE m.tenant_id = :t"), {"t": tid}).all() == [("demo-test1@demo.invalid", "OWNER")]


def test_clone_has_no_template_refs(db, as_owner, template):
    tid, _ = _clone(db)
    fks = [("subscriptions", "customer_id", "customers"), ("subscriptions", "plan_id", "plans"),
           ("tickets", "customer_id", "customers"), ("ticket_messages", "ticket_id", "tickets"),
           ("doc_chunks", "article_id", "articles"), ("agent_runs", "target_ticket_id", "tickets"),
           ("agent_steps", "run_id", "agent_runs"), ("pending_actions", "run_id", "agent_runs")]
    with as_owner() as s:
        for child, col, parent in fks:
            bad = s.scalar(text(f"SELECT count(*) FROM {child} c JOIN {parent} p ON p.id = c.{col} "
                                f"WHERE c.tenant_id = :t AND p.tenant_id <> :t"), {"t": tid})
            assert bad == 0, f"{child}.{col}"
        # Öneri argümanındaki talep kimliği de demo talebine eşlenmiş.
        arg = s.scalar(text("SELECT (args->>'ticket_id')::int FROM pending_actions WHERE tenant_id = :t"), {"t": tid})
        assert s.scalar(text("SELECT tenant_id FROM tickets WHERE id = :i"), {"i": arg}) == tid


def test_clone_isolation(db, template):
    tid, _ = _clone(db)
    set_tenant(db, tid)
    ids = set(db.scalars(select(Ticket.id)))
    assert ids and db.scalar(text("SELECT count(*) FROM tickets WHERE tenant_id <> :t"), {"t": tid}) == 0  # RLS
    set_tenant(db, template)
    assert ids.isdisjoint(db.scalars(select(Ticket.id)))


def test_clone_without_template(db, as_owner):
    with as_owner() as s:
        s.execute(text("UPDATE tenants SET kind = 'SEED' WHERE kind = 'TEMPLATE'"))
    with pytest.raises(ServiceUnavailableError, match="Demo hazır değil"):
        _clone(db)


def test_clone_full(db, template):
    _clone(db, "demo-a@demo.invalid", p_max=1000)
    with pytest.raises(ServiceUnavailableError, match="çok fazla demo"):
        n = db.scalar(text("SELECT count(*) FROM tenants WHERE kind = 'DEMO'"))
        _clone(db, "demo-b@demo.invalid", p_max=n)


def test_clone_limit_concurrent(postgres):
    """Sınır aynı anda iki tıklamada aşılmaz: ikinci istek kilidi bekler, sonra sayıyı görür."""
    from sqlalchemy.orm import Session

    from app.core.db import engine, require_owner_engine
    owner = require_owner_engine()
    with owner.begin() as c:
        made_template = c.scalar(text("SELECT count(*) FROM tenants WHERE kind = 'TEMPLATE'")) == 0
        if made_template:
            c.execute(text("INSERT INTO tenants (slug, name, description, kind) "
                           "VALUES ('demo-sablon-test', 'Şablon', '', 'TEMPLATE')"))
        limit = c.scalar(text("SELECT count(*) FROM tenants WHERE kind = 'DEMO'")) + 1
    created: list[int] = []
    errors: list[Exception] = []
    try:
        first = Session(engine)
        created.append(tenant_fns.call(first, "clone_demo_tenant", p_email="demo-es1@demo.invalid", p_max=limit)[0])

        def second():
            with Session(engine) as s2:
                try:
                    created.append(tenant_fns.call(s2, "clone_demo_tenant", p_email="demo-es2@demo.invalid",
                                                   p_max=limit)[0])
                    s2.commit()
                except ServiceUnavailableError as e:
                    errors.append(e)
        t = threading.Thread(target=second)
        t.start()
        t.join(1.0)
        assert t.is_alive()
        first.commit()
        first.close()
        t.join(10)
        assert len(errors) == 1 and len(created) == 1
    finally:
        with owner.begin() as c:
            c.execute(text("DELETE FROM tenants WHERE id = ANY(:ids)"), {"ids": created})
            if made_template:
                c.execute(text("DELETE FROM tenants WHERE slug = 'demo-sablon-test'"))
            c.execute(text("DELETE FROM users WHERE email IN ('demo-es1@demo.invalid', 'demo-es2@demo.invalid')"))


def _tenant(s, slug, kind, hours_old):
    return s.scalar(text("INSERT INTO tenants (slug, name, description, kind, created_at) VALUES "
                         "(:s, :s, '', :k, now() - make_interval(hours => :h)) RETURNING id"),
                    {"s": slug, "k": kind, "h": hours_old})


def _purge(db):
    return tenant_fns.call_rows(db, "purge_demo_tenants", p_ttl="24 hours")[0][0]


def test_purge_only_old_demo(db, as_owner):
    with as_owner() as s:
        ids = {k: _tenant(s, f"p-{k.lower()}-{h}", k, h) for k, h in
               [("DEMO", 30), ("SIGNUP", 30), ("SEED", 30), ("TEMPLATE", 30)]}
        fresh = _tenant(s, "p-demo-yeni", "DEMO", 1)
        uid = s.scalar(text("INSERT INTO users (email, name) VALUES ('demo-eski@demo.invalid', 'd') RETURNING id"))
        s.execute(text("INSERT INTO memberships (user_id, tenant_id, role) VALUES (:u, :t, 'OWNER')"),
                  {"u": uid, "t": ids["DEMO"]})
    assert _purge(db) == 1
    with as_owner() as s:
        left = set(s.scalars(text("SELECT id FROM tenants WHERE id = ANY(:i)"), {"i": [*ids.values(), fresh]}))
        assert left == {ids["SIGNUP"], ids["SEED"], ids["TEMPLATE"], fresh}
        assert s.scalar(text("SELECT count(*) FROM users WHERE id = :u"), {"u": uid}) == 0  # demo kullanıcısı da


def test_purge_keeps_demo_user_with_other_membership(db, as_owner):
    with as_owner() as s:
        old = _tenant(s, "p-demo-eski", "DEMO", 30)
        uid = s.scalar(text("INSERT INTO users (email, name) VALUES ('demo-kalir@demo.invalid', 'd') RETURNING id"))
        s.execute(text("INSERT INTO memberships (user_id, tenant_id, role) VALUES (:u, :t, 'OWNER'), (:u, 1, 'VIEWER')"),
                  {"u": uid, "t": old})
    _purge(db)
    with as_owner() as s:
        assert s.scalar(text("SELECT count(*) FROM users WHERE id = :u"), {"u": uid}) == 1


def test_purge_from_housekeeping(db, as_owner):
    from app import worker
    with as_owner() as s:
        old = _tenant(s, "p-demo-ev", "DEMO", 30)
    worker.housekeeping(db, datetime.now(timezone.utc))
    with as_owner() as s:
        assert s.scalar(text("SELECT count(*) FROM tenants WHERE id = :t"), {"t": old}) == 0


def test_every_foreign_key_has_leading_index(db):
    """Silmede (demo temizliği, CASCADE) Postgres her silinen satır için bağlı tabloyu yabancı anahtar
    sütunuyla arar. Sütun bir index'in ilk sütunu değilse tablo baştan sona taranır: saas verisinde tek
    demo silmek 13 sn sürdü ((tenant_id, ticket_id) index'i 'ticket_id = ?' aramasına yaramıyor)."""
    missing = db.execute(text("""
        SELECT c.conrelid::regclass::text || '.' || a.attname FROM pg_constraint c
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
        WHERE c.contype = 'f' AND c.connamespace = 'public'::regnamespace
          AND NOT EXISTS (SELECT 1 FROM pg_index i WHERE i.indrelid = c.conrelid AND i.indkey[0] = c.conkey[1])
        ORDER BY 1""")).scalars().all()
    assert missing == []


TOOLS = [{"name": "list_invoices", "description": "x", "input_schema": {"type": "object"}, "read_only": True},
         {"name": "refund", "description": "y", "input_schema": {"type": "object"}, "read_only": False}]


def _mcp_rows(s, tenant):
    return s.execute(text("SELECT label, url, auth, enabled_tools FROM mcp_servers WHERE tenant_id = :t"),
                     {"t": tenant}).all()


def test_template_has_keyless_mcp_and_clone_copies_it(db, as_owner):
    from app.core import config
    from seed.demo_template import build
    with as_owner() as s:
        tid = build(s, fetch=lambda ep: TOOLS)
        set_tenant(s, 1)
        assert _mcp_rows(s, tid) == [("Ödeme sistemi", config.DEMO_EGRESS_ALLOW[0], "none", ["list_invoices"])]
    demo_tid, _ = _clone(db)
    with as_owner() as s:
        assert _mcp_rows(s, demo_tid) == _mcp_rows(s, tid)
        rules = [s.execute(text("SELECT name, recipients, cc FROM mail_rules WHERE tenant_id = :t ORDER BY name"),
                           {"t": t}).all() for t in (tid, demo_tid)]
        assert len(rules[0]) == 3 and rules[0] == rules[1]


def test_template_without_mcp_when_unreachable_or_not_asked(as_owner):
    from app.agent.mcp_client import McpUnavailable
    from seed.demo_template import build

    def down(ep):
        raise McpUnavailable("MCP sunucusuna ulaşılamadı (bağlantı reddedildi).")
    with as_owner() as s:
        tid = build(s, fetch=down)
        assert _mcp_rows(s, tid) == []
        tid = build(s)  # testler ve ağsız kurulum: fetch yoksa MCP eklenmez
        assert _mcp_rows(s, tid) == []
        set_tenant(s, 1)
