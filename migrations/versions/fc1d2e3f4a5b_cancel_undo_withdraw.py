"""Vazgeçme, geri alma, talebi geri çekme (DECISIONS #76).

agent_runs CANCELLED: çalışan görevden vazgeçti. pending_actions CANCELLED: önerisi de kapandı;
UNDONE: uygulanmıştı, geri alındı. tickets WITHDRAWN: müşteri talebini geri çekti.
pending_actions.undo: uygulama anındaki eski değerler (dış işlemde ve eski kayıtlarda NULL = geri alınamaz).

Revision ID: fc1d2e3f4a5b
Revises: fb1c2d3e4f5a
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "fc1d2e3f4a5b"
down_revision: Union[str, Sequence[str], None] = "fb1c2d3e4f5a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (tablo, kısıt, eski değerler, yeni değer -> geri dönüşte yazılacak eski değer)
CHECKS = (
    ("agent_runs", "ck_runstatus", ("RUNNING", "WAITING_APPROVAL", "DONE", "FAILED"), {"CANCELLED": "FAILED"}),
    ("pending_actions", "ck_actionstatus", ("PENDING", "APPROVED", "REJECTED", "EXECUTED", "FAILED", "UNKNOWN"),
     {"CANCELLED": "REJECTED", "UNDONE": "EXECUTED"}),
    ("tickets", "ck_ticketstatus", ("OPEN", "IN_PROGRESS", "WAITING", "RESOLVED"), {"WITHDRAWN": "RESOLVED"}),
)


def _check(table: str, name: str, values: tuple[str, ...]) -> None:
    op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, f"status IN ({', '.join(repr(v) for v in values)})")


def upgrade() -> None:
    op.add_column("pending_actions", sa.Column("undo", JSONB, nullable=True))
    for table, name, old, new in CHECKS:
        _check(table, name, (*old, *new))


def downgrade() -> None:
    for table, name, old, new in CHECKS:
        for value, fallback in new.items():
            op.execute(f"UPDATE {table} SET status = '{fallback}' WHERE status = '{value}'")
        _check(table, name, old)
    op.drop_column("pending_actions", "undo")
