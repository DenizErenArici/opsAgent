"""Zil (DECISIONS #84): kişinin bildirimlere en son baktığı an, üyelik satırında.

Uygulama rolü memberships'te sadece bu kolonu günceller; rol ve şirket yine yalnızca SQL fonksiyonlarıyla değişir.
Hangi satır: own_row politikası (c3d4e5f6a7b8) UPDATE'te de geçerli, kişi sadece kendi satırına yazar.

Revision ID: fe3f4a5b6c7d
Revises: fd2e3f4a5b6c
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "fe3f4a5b6c7d"
down_revision: Union[str, Sequence[str], None] = "fd2e3f4a5b6c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("memberships", sa.Column("notifications_seen_at", sa.DateTime(timezone=True)))
    op.execute("GRANT UPDATE (notifications_seen_at) ON memberships TO opsagent_app")


def downgrade() -> None:
    op.execute("REVOKE UPDATE (notifications_seen_at) ON memberships FROM opsagent_app")
    op.drop_column("memberships", "notifications_seen_at")
