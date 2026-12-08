"""tickets.subject/body trigram index: ILIKE '%kelime%' araması tabloyu taramasın

Revision ID: e5c3f4a8b9d0
Revises: d4b2e3f6a7c8
"""
from typing import Sequence, Union

from alembic import op

revision: str = "e5c3f4a8b9d0"
down_revision: Union[str, Sequence[str], None] = "d4b2e3f6a7c8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # B-tree, başında % olan aramada işe yaramaz; trigram (3 harflik parçalar) index'i yarar.
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE INDEX ix_tickets_subject_trgm ON tickets USING gin (subject gin_trgm_ops)")
    op.execute("CREATE INDEX ix_tickets_body_trgm ON tickets USING gin (body gin_trgm_ops)")


def downgrade() -> None:
    op.execute("DROP INDEX ix_tickets_body_trgm")
    op.execute("DROP INDEX ix_tickets_subject_trgm")
