"""İzlenebilirlik (28 Aralık, DECISIONS #64): aynı mesajdaki ayrı istekler run'da madde madde.

agent_runs.requests: [{"no": 1, "text": maskeli alt istek, "refs": [alt isteğin aramasında gelen kaynaklar]}];
bölünmeyen (tek istekli) run'da NULL. Madde durumu (kaynaklı cevap / bağlı öneri) okurken hesaplanır.

Revision ID: fa0b1c2d3e4f
Revises: f9b0c1d2e3f4
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "fa0b1c2d3e4f"
down_revision: Union[str, Sequence[str], None] = "f9b0c1d2e3f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("requests", JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("agent_runs", "requests")
