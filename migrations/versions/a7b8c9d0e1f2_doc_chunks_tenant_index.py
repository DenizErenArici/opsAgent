"""doc_chunks: (tenant_id, embedder) index'i (Aşama 1c ölçümü)

docs.search'teki embedder bütünlük kontrolü her aramada çalışır; index yokken 1.000 kiracıda
tüm doc_chunks taranıyordu (25 ms, kiracı sayısıyla doğrusal).

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
"""
from typing import Sequence, Union

from alembic import op

revision: str = "a7b8c9d0e1f2"
down_revision: Union[str, Sequence[str], None] = "f6a7b8c9d0e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("ix_doc_chunks_tenant_embedder", "doc_chunks", ["tenant_id", "embedder"])


def downgrade() -> None:
    op.drop_index("ix_doc_chunks_tenant_embedder", table_name="doc_chunks")
