"""Widget talepleri: ilk müşteri metni CUSTOMER mesajı olarak da eklenir (seed kuralı)

27 Aralık: widget yolu metni sadece tickets.body'ye yazıyordu; panel yazışmayı mesajlardan gösterdiği için
çalışan müşterinin yazdığını göremiyordu. Bu migration eksik olanlara mesajı ekler (silme yok).
Geri alma bilerek boş: eklenen mesajlar müşterinin gerçek metni, ayırt etmeden silmek veri kaybı olur.

Revision ID: c4d5e6f7a8b9
Revises: b3c4d5e6f7a8
"""
from typing import Sequence, Union

from alembic import op

revision: str = "c4d5e6f7a8b9"
down_revision: Union[str, Sequence[str], None] = "b3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        INSERT INTO ticket_messages (tenant_id, ticket_id, kind, author, body, created_at)
        SELECT t.tenant_id, t.id, 'CUSTOMER', left(coalesce(c.contact_name, 'Müşteri'), 100), t.body, t.created_at
        FROM tickets t JOIN customers c ON c.id = t.customer_id
        WHERE t.channel = 'WIDGET' AND NOT EXISTS (
            SELECT 1 FROM ticket_messages m WHERE m.ticket_id = t.id AND m.kind = 'CUSTOMER')
    """)


def downgrade() -> None:
    pass
