"""agent_steps.model: adımı hangi model üretti (yedekleme için); model adları 200 karakter

Yedekleme sırası adları birleştirir (gemini-...,hf.co/.../Qwen3-8B-GGUF:Q4_K_M): 64 yetmez.

Revision ID: b1c2d3e4f5a6
Revises: a8b9c0d1e2f3
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b1c2d3e4f5a6"
down_revision: Union[str, Sequence[str], None] = "a8b9c0d1e2f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_steps", sa.Column("model", sa.String(200), nullable=True))
    op.alter_column("agent_runs", "model", type_=sa.String(200), existing_type=sa.String(64))


def downgrade() -> None:
    op.alter_column("agent_runs", "model", type_=sa.String(64), existing_type=sa.String(200))
    op.drop_column("agent_steps", "model")
