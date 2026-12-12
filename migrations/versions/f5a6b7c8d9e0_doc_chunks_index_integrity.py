"""doc_chunks.embedder + source_md5: indeks bütünlüğü (Faz D)

- embedder: parçayı hangi model vektörledi. Sorgudaki embedder farklıysa arama hata verir
  (farklı modellerin vektörleri karşılaştırılamaz).
- source_md5: indekslenirken makalenin (başlık + gövde) özeti. Makale sonradan değiştiyse
  parça bayattır; arama güncel metni döndürür (docs.search).

Mevcut satırlar: bu migration'a kadar indeksi kuran tek model qwen3-embedding:0.6b
(FakeEmbedder sadece rollback'li testlerde). Hash Python'daki docs.source_md5 ile aynı formül.

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f5a6b7c8d9e0"
down_revision: Union[str, Sequence[str], None] = "e4f5a6b7c8d9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("doc_chunks", sa.Column("embedder", sa.String(100), nullable=True))
    op.add_column("doc_chunks", sa.Column("source_md5", sa.String(32), nullable=True))
    op.execute("UPDATE doc_chunks SET embedder = 'qwen3-embedding:0.6b'")
    op.execute("""
        UPDATE doc_chunks c SET source_md5 = md5(a.title || E'\\n\\n' || a.body)
        FROM articles a WHERE a.id = c.article_id
    """)
    op.alter_column("doc_chunks", "embedder", nullable=False)
    op.alter_column("doc_chunks", "source_md5", nullable=False)


def downgrade() -> None:
    op.drop_column("doc_chunks", "source_md5")
    op.drop_column("doc_chunks", "embedder")
