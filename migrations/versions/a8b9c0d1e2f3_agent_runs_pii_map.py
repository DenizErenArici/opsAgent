"""agent_runs.pii_map: run'ın etiket eşlemesi (worker ve onay sonrası tur için)

Revision ID: a8b9c0d1e2f3
Revises: f7a1b2c3d4e5
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "a8b9c0d1e2f3"
down_revision: Union[str, Sequence[str], None] = "f7a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("pii_map", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_runs", "pii_map")
