"""api_keys: uygulama rolü sadece last_used_at'i güncelleyebilir (1b son inceleme bulgusu)

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
"""
from typing import Sequence, Union

from alembic import op

revision: str = "f6a7b8c9d0e1"
down_revision: Union[str, Sequence[str], None] = "e5f6a7b8c9d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("REVOKE UPDATE ON api_keys FROM opsagent_app")
    op.execute("GRANT UPDATE (last_used_at) ON api_keys TO opsagent_app")


def downgrade() -> None:
    op.execute("REVOKE UPDATE (last_used_at) ON api_keys FROM opsagent_app")
    op.execute("GRANT UPDATE ON api_keys TO opsagent_app")
