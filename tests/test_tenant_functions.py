"""Aşama 6a Task 2: şirket/üyelik yazmaları sahip yetkisiyle çalışan tek amaçlı fonksiyonlarda.
Uygulama rolü tenants/users/memberships'e doğrudan yazamaz (spec anti-hedefi)."""
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.errors import ConflictError, ForbiddenError
from app.models.tables import TENANT_TABLES
from app.services import tenant_fns


def _uid(as_owner, email):
    with as_owner() as s:
        return s.scalar(text("SELECT id FROM users WHERE email = :e"), {"e": email})


def _as(db, user_id, tenant_id=1):
    db.execute(text("SELECT set_config('app.user_id', :u, true), set_config('app.tenant_id', :t, true)"),
               {"u": str(user_id), "t": str(tenant_id)})


def _invite(as_owner, tenant_id=1, email="yeni@example.com", token="tok1", **cols):
    vals = {"expires_at": datetime.now(timezone.utc) + timedelta(days=7), "accepted_at": None, "revoked_at": None} | cols
    with as_owner() as s:
        s.execute(text("INSERT INTO invites (tenant_id, email, role, token_hash, invited_by, expires_at, accepted_at, "
                       "revoked_at) VALUES (:t, :e, 'AGENT', :h, 'sahip@example.com', :x, :a, :r)"),
                  {"t": tenant_id, "e": email, "h": token, "x": vals["expires_at"], "a": vals["accepted_at"],
                   "r": vals["revoked_at"]})


@pytest.mark.parametrize("sql", [
    "INSERT INTO tenants (slug, name, description) VALUES ('x', 'X', '')",
    "INSERT INTO users (email, name) VALUES ('x@example.com', 'X')",
    "INSERT INTO memberships (user_id, tenant_id, role) VALUES (1, 1, 'OWNER')",
])
def test_app_role_cannot_insert_identity(db, sql):
    with pytest.raises(ProgrammingError, match="permission denied"), db.begin_nested():
        db.execute(text(sql))


def test_create_tenant_new_user_owner(db, as_owner):
    tid, uid = tenant_fns.call(db, "create_tenant", p_email="Yeni.Kurucu@Example.com", p_name="Çiçek Muhasebe",
                               p_description="çiçekçilere muhasebe", p_kind="SIGNUP")
    with as_owner() as s:
        assert s.execute(text("SELECT slug, kind FROM tenants WHERE id = :t"), {"t": tid}).one() == ("cicek-muhasebe", "SIGNUP")
        assert s.execute(text("SELECT email FROM users WHERE id = :u"), {"u": uid}).scalar() == "yeni.kurucu@example.com"
        assert s.execute(text("SELECT role FROM memberships WHERE user_id = :u AND tenant_id = :t"),
                         {"u": uid, "t": tid}).scalar() == "OWNER"


def test_create_tenant_existing_user_adds_membership(db, as_owner):
    with as_owner() as s:
        before = s.scalar(text("SELECT count(*) FROM users"))
    tid, uid = tenant_fns.call(db, "create_tenant", p_email="SAHIP@example.com", p_name="İkinci Şirket",
                               p_description="", p_kind="SIGNUP")
    assert uid == _uid(as_owner, "sahip@example.com")
    with as_owner() as s:
        assert s.scalar(text("SELECT count(*) FROM users")) == before
        assert s.scalar(text("SELECT slug FROM tenants WHERE id = :t"), {"t": tid}) == "ikinci-sirket"


def test_create_tenant_slug_collision(db, as_owner):
    tid, _ = tenant_fns.call(db, "create_tenant", p_email="a@example.com", p_name="Defterix", p_description="",
                             p_kind="SIGNUP")
    tid3, _ = tenant_fns.call(db, "create_tenant", p_email="b@example.com", p_name="DEFTERIX!", p_description="",
                              p_kind="SIGNUP")
    with as_owner() as s:
        slugs = dict(s.execute(text("SELECT id, slug FROM tenants WHERE id IN (:a, :b)"), {"a": tid, "b": tid3}).all())
    assert (slugs[tid], slugs[tid3]) == ("defterix-2", "defterix-3")


@pytest.mark.parametrize("kind", ["SEED", "TEMPLATE", "x"])
def test_create_tenant_rejects_other_kinds(db, kind):
    with pytest.raises(ConflictError):
        tenant_fns.call(db, "create_tenant", p_email="a@example.com", p_name="X", p_description="", p_kind=kind)


def test_accept_invite_creates_user_and_membership(db, as_owner):
    _invite(as_owner, email="yeni@example.com")
    tid, uid = tenant_fns.call(db, "accept_invite", p_token_hash="tok1", p_email="Yeni@Example.com")
    assert tid == 1
    with as_owner() as s:
        assert s.scalar(text("SELECT role FROM memberships WHERE user_id = :u AND tenant_id = 1"), {"u": uid}) == "AGENT"
        assert s.scalar(text("SELECT accepted_at IS NOT NULL FROM invites WHERE token_hash = 'tok1'")) is True
    assert tenant_fns.call_rows(db, "invite_lookup", p_token_hash="tok1")[0].state == "used"


@pytest.mark.parametrize("case", ["wrong_email", "expired", "revoked", "used", "missing"])
def test_accept_invite_invalid(db, as_owner, case):
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    cols = {"expired": {"expires_at": past}, "revoked": {"revoked_at": past}, "used": {"accepted_at": past}}.get(case, {})
    _invite(as_owner, **cols)
    email = "baska@example.com" if case == "wrong_email" else "yeni@example.com"
    token = "yok" if case == "missing" else "tok1"
    with pytest.raises(ConflictError, match="Davet geçersiz"):
        tenant_fns.call(db, "accept_invite", p_token_hash=token, p_email=email)
    if case in ("expired", "revoked", "used"):
        assert tenant_fns.call_rows(db, "invite_lookup", p_token_hash="tok1")[0].state == case
    assert tenant_fns.call_rows(db, "invite_lookup", p_token_hash="yok") == []


def test_accept_invite_concurrent_single_membership(postgres):
    """İki sekme aynı anda kabul eder: ilki kilidi tutarken ikincisi bekler, sonra 'kullanılmış' görür."""
    from app.core.db import engine, require_owner_engine
    from app.core.errors import ConflictError as Conflict
    owner = require_owner_engine()
    email = "eszaman.davet@example.com"
    with owner.begin() as c:
        tid = c.execute(text("SELECT tenant_id FROM create_tenant('eszaman.kurucu@example.com', 'Eşzaman Test', '', "
                             "'SIGNUP')")).scalar()
        c.execute(text("INSERT INTO invites (tenant_id, email, role, token_hash, invited_by, expires_at) VALUES "
                       "(:t, :e, 'VIEWER', 'eszaman-tok', 'x', now() + interval '1 day')"), {"t": tid, "e": email})
    errors: list[Exception] = []
    try:
        from sqlalchemy.orm import Session
        first = Session(engine)
        tenant_fns.call(first, "accept_invite", p_token_hash="eszaman-tok", p_email=email)  # kilit tutuluyor

        def second():
            with Session(engine) as s2:
                try:
                    tenant_fns.call(s2, "accept_invite", p_token_hash="eszaman-tok", p_email=email)
                    s2.commit()
                except Conflict as e:
                    errors.append(e)
        t = threading.Thread(target=second)
        t.start()
        t.join(1.0)
        assert t.is_alive()  # ikinci istek ilkinin kilidini bekliyor
        first.commit()
        first.close()
        t.join(10)
        assert len(errors) == 1
        with owner.connect() as c:
            assert c.execute(text("SELECT count(*) FROM memberships WHERE tenant_id = :t"), {"t": tid}).scalar() == 2
    finally:
        with owner.begin() as c:
            c.execute(text("DELETE FROM tenants WHERE id = :t"), {"t": tid})
            c.execute(text("DELETE FROM users WHERE email IN (:a, 'eszaman.kurucu@example.com') "
                           "AND NOT EXISTS (SELECT 1 FROM memberships m WHERE m.user_id = users.id)"), {"a": email})


def test_team_members_only_own_tenant(db, as_owner):
    _as(db, _uid(as_owner, "sahip@example.com"))
    emails = {r.email for r in tenant_fns.call_rows(db, "team_members")}
    assert {"sahip@example.com", "onay@example.com", "danisman@example.com"} <= emails
    assert "sahip.rezervix@example.com" not in emails
    _as(db, _uid(as_owner, "sahip.rezervix@example.com"))  # Defterix üyesi değil
    assert tenant_fns.call_rows(db, "team_members") == []


def test_last_owner_cannot_be_demoted(db, as_owner):
    me = _uid(as_owner, "sahip@example.com")
    _as(db, me)
    with pytest.raises(ConflictError, match="son sahibi"):
        tenant_fns.call(db, "set_member_role", p_user_id=me, p_role="APPROVER")


def test_two_owners_one_can_demote(db, as_owner):
    me, other = _uid(as_owner, "sahip@example.com"), _uid(as_owner, "onay@example.com")
    _as(db, me)
    tenant_fns.call(db, "set_member_role", p_user_id=other, p_role="OWNER")
    tenant_fns.call(db, "set_member_role", p_user_id=me, p_role="APPROVER")
    roles = {r.email: r.role for r in tenant_fns.call_rows(db, "team_members")}
    assert (roles["sahip@example.com"], roles["onay@example.com"]) == ("APPROVER", "OWNER")


def test_owner_cannot_remove_self_but_removes_other(db, as_owner):
    me, other = _uid(as_owner, "sahip@example.com"), _uid(as_owner, "izleyici@example.com")
    _as(db, me)
    with pytest.raises(ConflictError, match="Kendinizi"):
        tenant_fns.call(db, "remove_member", p_user_id=me)
    tenant_fns.call(db, "remove_member", p_user_id=other)
    assert "izleyici@example.com" not in {r.email for r in tenant_fns.call_rows(db, "team_members")}


def test_non_owner_forbidden(db, as_owner):
    _as(db, _uid(as_owner, "onay@example.com"))
    with pytest.raises(ForbiddenError):
        tenant_fns.call(db, "set_member_role", p_user_id=_uid(as_owner, "izleyici@example.com"), p_role="AGENT")
    with pytest.raises(ForbiddenError):
        tenant_fns.call(db, "remove_member", p_user_id=_uid(as_owner, "izleyici@example.com"))


def test_delete_tenant_cascades(db, as_owner):
    tid, _ = tenant_fns.call(db, "create_tenant", p_email="silinecek@example.com", p_name="Silinecek", p_description="",
                             p_kind="SIGNUP")
    with as_owner() as s:
        cid = s.scalar(text("INSERT INTO customers (tenant_id, company_name, contact_name, email) "
                            "VALUES (:t, 'A', 'B', 'c@example.com') RETURNING id"), {"t": tid})
        tk = s.scalar(text("INSERT INTO tickets (tenant_id, customer_id, subject, body, category, priority, status, "
                           "channel) VALUES (:t, :c, 'k', 'g', 'OTHER', 'LOW', 'OPEN', 'PANEL') RETURNING id"),
                      {"t": tid, "c": cid})
        s.execute(text("INSERT INTO ticket_messages (tenant_id, ticket_id, kind, author, body) "
                       "VALUES (:t, :k, 'CUSTOMER', 'B', 'g')"), {"t": tid, "k": tk})
        s.execute(text("INSERT INTO agent_runs (id, tenant_id, question, model, status) "
                       "VALUES (gen_random_uuid(), :t, 'q', 'mock', 'DONE')"), {"t": tid})
        s.execute(text("DELETE FROM tenants WHERE id = :t"), {"t": tid})
        for table in [*TENANT_TABLES, "invites", "jobs", "memberships"]:
            assert s.scalar(text(f"SELECT count(*) FROM {table} WHERE tenant_id = :t"), {"t": tid}) == 0, table


@pytest.mark.parametrize(("name", "slug"), [("Demo Şablon", "sirket-demo-sablon"), ("eval", "sirket-eval"),
                                            ("Demo abc12345", "sirket-demo-abc12345")])
def test_create_tenant_reserved_slugs(db, as_owner, name, slug):
    """Kod incelemesi (28 Aralık): kayıt; şablonun, eval kiracısının ve demo kopyalarının adını alamaz."""
    tid, _ = tenant_fns.call(db, "create_tenant", p_email="a@example.com", p_name=name, p_description="",
                             p_kind="SIGNUP")
    with as_owner() as s:
        assert s.scalar(text("SELECT slug FROM tenants WHERE id = :t"), {"t": tid}) == slug


def test_create_tenant_signup_limit_per_owner(db):
    """Kod incelemesi (28 Aralık): yeni şirket açarak günlük ajan sınırı aşılmasın (sahip başına 3 SIGNUP)."""
    for i in range(3):
        tenant_fns.call(db, "create_tenant", p_email="cok@example.com", p_name=f"Şirket {i}", p_description="",
                        p_kind="SIGNUP")
    with pytest.raises(ConflictError, match="sınır"):
        tenant_fns.call(db, "create_tenant", p_email="COK@example.com", p_name="Dördüncü", p_description="",
                        p_kind="SIGNUP")
    tenant_fns.call(db, "create_tenant", p_email="cok@example.com", p_name="Demo", p_description="", p_kind="DEMO")


def test_create_tenant_does_not_block_other_tenants_writes(postgres):
    """Kod incelemesi (28 Aralık): şirket açılırken başka kiracıya FK'li ekleme beklemez (eskiden tablo kilidi)."""
    from app.core.db import require_owner_engine
    owner = require_owner_engine()
    with owner.connect() as a, owner.connect() as b:
        ta = a.begin()
        a.execute(text("SELECT * FROM create_tenant('kilit@example.com', 'Kilit Test', '', 'SIGNUP')"))
        tb = b.begin()
        try:
            b.execute(text("SET LOCAL lock_timeout = '1s'"))
            b.execute(text("SELECT 1 FROM tenants WHERE id = 1 FOR KEY SHARE"))  # FK kontrolünün aldığı kilit
        finally:
            tb.rollback()
            ta.rollback()
