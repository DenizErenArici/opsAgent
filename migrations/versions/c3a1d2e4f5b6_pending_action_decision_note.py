"""pending_actions.decision_note: ret gerekçesi / uygulama hatası

Revision ID: c3a1d2e4f5b6
Revises: bafb6988517f
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3a1d2e4f5b6"
down_revision: Union[str, Sequence[str], None] = "bafb6988517f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pending_actions", sa.Column("decision_note", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("pending_actions", "decision_note")
