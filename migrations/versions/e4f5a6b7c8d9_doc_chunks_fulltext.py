"""doc_chunks.tsv: tam metin arama (hibrit arama, Faz D)

Generated column değil: başlık articles tablosunda, generated column başka tabloyu okuyamaz.
Değeri parçayı yazan tek yer (docs.reindex_article) doldurur; burada mevcut satırlar doldurulur.

Revision ID: e4f5a6b7c8d9
Revises: d3e4f5a6b7c8
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import TSVECTOR

revision: str = "e4f5a6b7c8d9"
down_revision: Union[str, Sequence[str], None] = "d3e4f5a6b7c8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("doc_chunks", sa.Column("tsv", TSVECTOR(), nullable=True))
    op.execute("""
        UPDATE doc_chunks c SET tsv = to_tsvector('turkish', a.title || E'\\n\\n' || c.content)
        FROM articles a WHERE a.id = c.article_id
    """)
    op.create_index("ix_doc_chunks_tsv", "doc_chunks", ["tsv"], postgresql_using="gin")


def downgrade() -> None:
    op.drop_index("ix_doc_chunks_tsv", table_name="doc_chunks")
    op.drop_column("doc_chunks", "tsv")
