"""doc_chunks: makale parçaları + vektörleri (RAG, Qwen3-Embedding-0.6B, 1024 boyut)

Revision ID: d4b2e3f6a7c8
Revises: c3a1d2e4f5b6
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "d4b2e3f6a7c8"
down_revision: Union[str, Sequence[str], None] = "c3a1d2e4f5b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "doc_chunks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("article_id", sa.Integer(),
                  sa.ForeignKey("articles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_no", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(1024), nullable=False),
        sa.UniqueConstraint("article_id", "chunk_no"),
    )
    # HNSW + kosinüs: yaklaşık en yakın komşu araması; birkaç yüz parçada da milyonda da hızlı.
    op.execute("CREATE INDEX ix_doc_chunks_embedding ON doc_chunks "
               "USING hnsw (embedding vector_cosine_ops)")


def downgrade() -> None:
    op.drop_table("doc_chunks")
