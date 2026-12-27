"""MCP sunucusuna görünen ad (label)

27 Aralık (kullanıcı kararı): panel serbest bir ad gösterir ("Ödeme sistemi"); `name` ajan için teknik
ad olarak kalır (ASCII, label'dan türetilir, değişmez). Var olan satırlarda label = name.

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e6f7a8b9c0d1"
down_revision: Union[str, Sequence[str], None] = "d5e6f7a8b9c0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("mcp_servers", sa.Column("label", sa.String(40), nullable=True))
    op.execute("UPDATE mcp_servers SET label = name")
    op.alter_column("mcp_servers", "label", nullable=False)


def downgrade() -> None:
    op.drop_column("mcp_servers", "label")
