"""ticket_messages.review: denetleyen ajanın taslak kararı (Aşama 4, DECISIONS #49)

{"status": "PASSED|OBJECTED|UNCHECKED", "issues": [...], "model": "..."}; sadece ajan taslaklarında dolu.
Yetki tablo düzeyinde (a1b2c3d4e5f6): uygulama rolüne ek GRANT gerekmez.

Revision ID: c9d0e1f2a3b4
Revises: b8c9d0e1f2a3
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "c9d0e1f2a3b4"
down_revision: Union[str, Sequence[str], None] = "b8c9d0e1f2a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("ticket_messages", sa.Column("review", JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("ticket_messages", "review")
