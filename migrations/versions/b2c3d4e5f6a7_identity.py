"""Kimlik tabloları: users, memberships, login_codes, auth_sessions, api_keys, rate_limits (Aşama 1b)

- Hepsi platform tablosu: RLS yok (kiracı bilinmeden okunur: girişte kullanıcının şirketleri,
  API anahtarının şirketi). Bunun yerine uygulama rolüne (opsagent_app) en az yetki:
  kullanıcı, üyelik ve anahtar oluşturamaz (sahip rolüyle: seed, python -m app.admin);
  oturum silemez, iptal eder (revoked_at).
- Rol değerleri VARCHAR + CHECK (proje kuralı, enum_col).

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None

APP_ROLE = "opsagent_app"
ROLES = ("VIEWER", "AGENT", "APPROVER", "OWNER")
# tablo -> uygulama rolünün yetkileri (en az yetki; testi tests/test_identity_schema.py)
GRANTS = {
    "users": "SELECT",
    "memberships": "SELECT",
    "login_codes": "SELECT, INSERT, UPDATE",
    "auth_sessions": "SELECT, INSERT, UPDATE",
    "api_keys": "SELECT, UPDATE",
    "rate_limits": "SELECT, INSERT, UPDATE, DELETE",
}


def _ts(name: str, nullable: bool = True, default: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable,
                     server_default=sa.func.now() if default else None)


def _role() -> sa.Column:
    return sa.Column("role", sa.String(32), sa.CheckConstraint(
        "role IN (" + ", ".join(f"'{r}'" for r in ROLES) + ")", name="ck_role"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        _ts("created_at", nullable=False, default=True),
        _ts("disabled_at"),
    )
    op.create_index("uq_users_email_lower", "users", [sa.text("lower(email)")], unique=True)

    op.create_table(
        "memberships",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        _role(),
        _ts("created_at", nullable=False, default=True),
        sa.UniqueConstraint("user_id", "tenant_id", name="uq_memberships_user_tenant"),
    )

    op.create_table(
        "login_codes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        _ts("expires_at", nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        _ts("used_at"),
        _ts("created_at", nullable=False, default=True),
    )
    op.create_index("ix_login_codes_email_created", "login_codes", ["email", "created_at"])

    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE")),
        sa.Column("csrf_token", sa.String(64), nullable=False),
        _ts("created_at", nullable=False, default=True),
        _ts("last_seen_at", nullable=False, default=True),
        _ts("expires_at", nullable=False),
        _ts("revoked_at"),
        sa.Column("ip", sa.String(64)),
        sa.Column("user_agent", sa.String(200)),
    )

    op.create_table(
        "api_keys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("prefix", sa.String(16), nullable=False, unique=True),
        sa.Column("key_hash", sa.String(64), nullable=False),
        _role(),
        _ts("created_at", nullable=False, default=True),
        _ts("last_used_at"),
        _ts("revoked_at"),
    )

    op.create_table(
        "rate_limits",
        sa.Column("key", sa.String(200), primary_key=True),
        _ts("window_start", nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
    )

    for table, privileges in GRANTS.items():
        op.execute(f"GRANT {privileges} ON {table} TO {APP_ROLE}")
    # login_codes ve auth_sessions'a INSERT için id sayaçları.
    for table in ("login_codes", "auth_sessions"):
        op.execute(f"GRANT USAGE, SELECT ON SEQUENCE {table}_id_seq TO {APP_ROLE}")


def downgrade() -> None:
    for table in ("rate_limits", "api_keys", "auth_sessions", "login_codes", "memberships", "users"):
        op.drop_table(table)
