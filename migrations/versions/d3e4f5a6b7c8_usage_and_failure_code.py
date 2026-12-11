"""agent_steps token/maliyet, agent_runs.failure_code (Faz C)

Revision ID: d3e4f5a6b7c8
Revises: c2d3e4f5a6b7
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d3e4f5a6b7c8"
down_revision: Union[str, Sequence[str], None] = "c2d3e4f5a6b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_steps", sa.Column("input_tokens", sa.Integer(), nullable=True))
    op.add_column("agent_steps", sa.Column("output_tokens", sa.Integer(), nullable=True))
    op.add_column("agent_steps", sa.Column("cost_usd", sa.Numeric(12, 8), nullable=True))
    op.add_column("agent_runs", sa.Column("failure_code", sa.String(32), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_runs", "failure_code")
    op.drop_column("agent_steps", "cost_usd")
    op.drop_column("agent_steps", "output_tokens")
    op.drop_column("agent_steps", "input_tokens")
