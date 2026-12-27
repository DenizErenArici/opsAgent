"""agent_runs.target_ticket_id: görev bir talebe bağlıysa yazma araçları sadece o talebe yazar

27 Aralık: widget talebi #1000001452'nin numarası VKN sanılıp maskelendi, ajan taslağı talep #1'e yazdı.
Maskeleme düzeltildi; bu kolon ikinci savunma: araç seviyesinde hedef kontrolü. Eski run'lar boş kalır.

Revision ID: b3c4d5e6f7a8
Revises: a2b3c4d5e6f7
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b3c4d5e6f7a8"
down_revision: Union[str, Sequence[str], None] = "a2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("target_ticket_id", sa.Integer(),
                                          sa.ForeignKey("tickets.id", ondelete="SET NULL")))


def downgrade() -> None:
    op.drop_column("agent_runs", "target_ticket_id")
