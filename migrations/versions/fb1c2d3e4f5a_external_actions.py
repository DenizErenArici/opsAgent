"""Onaylı dış yazma (Aşama 11): işlem kiracının MCP sunucusuna en çok bir kez gider.

pending_actions.external: hedef sunucu + adres + araç, sonra dış cevap (iç işlemde NULL).
pending_actions.sent_at: göndermeden önce commit edilir; worker ölürse işlem ikinci kez gönderilmez.
pending_actions.receipt: karar anındaki fiş (hedef, alan, eski, yeni); onaydan sonra "eski" değişmesin.
Durum UNKNOWN: istek gitti, cevap gelmedi; insan sonuçlandırır.

Revision ID: fb1c2d3e4f5a
Revises: fa0b1c2d3e4f
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "fb1c2d3e4f5a"
down_revision: Union[str, Sequence[str], None] = "fa0b1c2d3e4f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD = "status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXECUTED', 'FAILED')"
NEW = "status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXECUTED', 'FAILED', 'UNKNOWN')"


def upgrade() -> None:
    op.add_column("pending_actions", sa.Column("external", JSONB, nullable=True))
    op.add_column("pending_actions", sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("pending_actions", sa.Column("receipt", JSONB, nullable=True))
    op.drop_constraint("ck_actionstatus", "pending_actions", type_="check")
    op.create_check_constraint("ck_actionstatus", "pending_actions", NEW)


def downgrade() -> None:
    op.execute("UPDATE pending_actions SET status = 'FAILED' WHERE status = 'UNKNOWN'")
    op.drop_constraint("ck_actionstatus", "pending_actions", type_="check")
    op.create_check_constraint("ck_actionstatus", "pending_actions", OLD)
    op.drop_column("pending_actions", "receipt")
    op.drop_column("pending_actions", "sent_at")
    op.drop_column("pending_actions", "external")
