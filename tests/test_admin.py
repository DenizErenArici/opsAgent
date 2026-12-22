"""Yönetim komutu (python -m app.admin): kullanıcı ve API anahtarı (Aşama 1b Task 4)."""
from sqlalchemy import select, text

from app import admin
from app.models.enums import Role
from app.models.tables import ApiKey, Membership, User
from app.services import auth


def test_api_key_create_works_and_secret_not_stored(anon_client, as_owner, capsys):
    with as_owner() as s:
        assert admin.main(["api-key", "create", "--tenant", "defterix", "--name", "ci", "--role", "VIEWER"], s) == 0
    key = capsys.readouterr().out.strip().splitlines()[-1]
    _, prefix, secret = key.split("_", 2)
    with as_owner() as s:
        row = s.scalar(select(ApiKey).where(ApiKey.prefix == prefix))
        dump = s.scalar(text("SELECT string_agg(api_keys::text, '|') FROM api_keys"))
    assert row.key_hash != secret and secret not in dump and row.role == Role.VIEWER
    r = anon_client.get("/api/v1/plans", headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 200


def test_api_key_list_never_shows_key(as_owner, capsys):
    with as_owner() as s:
        key = admin.create_api_key(s, "defterix", "liste", Role.AGENT)
        capsys.readouterr()
        assert admin.main(["api-key", "list", "--tenant", "defterix"], s) == 0
    out = capsys.readouterr().out
    assert key.split("_")[1] in out and key.split("_", 2)[2] not in out


def test_user_add_and_remove_revokes_sessions(as_owner, db):
    with as_owner() as s:
        assert admin.main(["user", "add", "--email", "Yeni@Example.com", "--name", "Yeni", "--tenant", "rezervix",
                           "--role", "AGENT"], s) == 0
        user = s.scalar(select(User).where(User.email == "yeni@example.com"))
        token, _ = auth.create_session(s, user, None, None)
        assert admin.main(["user", "remove", "--email", "yeni@example.com", "--tenant", "rezervix"], s) == 0
        assert s.scalar(select(Membership).where(Membership.user_id == user.id)) is None
    assert auth.load_session(db, token) is None


def test_user_add_updates_role(as_owner):
    with as_owner() as s:
        admin.main(["user", "add", "--email", "temsilci@example.com", "--name", "x", "--tenant", "defterix",
                    "--role", "APPROVER"], s)
        role = s.scalar(select(Membership.role).join(User).where(User.email == "temsilci@example.com"))
    assert role == Role.APPROVER


def test_unknown_tenant_exit_nonzero(as_owner, capsys):
    with as_owner() as s:
        assert admin.main(["api-key", "create", "--tenant", "yok-boyle", "--name", "x", "--role", "VIEWER"], s) != 0
    assert "yok-boyle" in capsys.readouterr().err


def test_admin_remove_without_membership_errors(as_owner, capsys):
    with as_owner() as s:
        assert admin.main(["user", "remove", "--email", "temsilci@example.com", "--tenant", "rezervix"], s) == 1
    assert "üyeliği yok" in capsys.readouterr().err


def test_admin_add_updates_name(as_owner):
    with as_owner() as s:
        admin.main(["user", "add", "--email", "temsilci@example.com", "--name", "Yeni Ad", "--tenant", "defterix",
                    "--role", "AGENT"], s)
        assert s.scalar(select(User.name).where(User.email == "temsilci@example.com")) == "Yeni Ad"
