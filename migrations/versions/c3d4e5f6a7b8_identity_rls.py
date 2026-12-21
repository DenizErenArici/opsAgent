"""users/memberships: uygulama rolü sadece kendi satırını görür (DECISIONS #42)

Kimlik sırası: girişte `app.login_email` (yazılan e-posta), oturumda `app.user_id` (app/services/auth.py
kurar, SET LOCAL). Ayar yoksa sıfır satır (fail-closed). FORCE yok: tablo sahibi (seed, app.admin) görür.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
"""
from typing import Sequence, Union

from alembic import op

revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USER_ID = "NULLIF(current_setting('app.user_id', true), '')::int"
LOGIN_EMAIL = "current_setting('app.login_email', true)"


def upgrade() -> None:
    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY own_row ON users USING (id = {USER_ID} OR lower(email) = {LOGIN_EMAIL})")
    op.execute("ALTER TABLE memberships ENABLE ROW LEVEL SECURITY")
    # Alt sorgu users politikasından geçer: girişte sadece o e-postanın üyelikleri.
    op.execute(f"CREATE POLICY own_row ON memberships USING (user_id = {USER_ID} "
               f"OR user_id IN (SELECT id FROM users WHERE lower(email) = {LOGIN_EMAIL}))")


def downgrade() -> None:
    for t in ("memberships", "users"):
        op.execute(f"DROP POLICY IF EXISTS own_row ON {t}")
        op.execute(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
