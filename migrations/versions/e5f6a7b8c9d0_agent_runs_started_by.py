"""agent_runs: görevi kim başlattı (Aşama 1c Task 4)

started_by: e-posta ya da "api:<anahtar adı>"; started_by_user_id: "benim görevlerim" filtresi
(API anahtarında boş). Eski run'lar boş kalır.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, Sequence[str], None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("started_by", sa.String(100)))
    op.add_column("agent_runs", sa.Column("started_by_user_id", sa.Integer()))
    op.create_index("ix_agent_runs_starter", "agent_runs", ["tenant_id", "started_by_user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_agent_runs_starter", table_name="agent_runs")
    op.drop_column("agent_runs", "started_by_user_id")
    op.drop_column("agent_runs", "started_by")
