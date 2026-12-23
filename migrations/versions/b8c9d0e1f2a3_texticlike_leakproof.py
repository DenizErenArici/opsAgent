"""ILIKE (texticlike) LEAKPROOF: RLS altında trigram index'i kullanılabilsin (Aşama 1c ölçümü, DECISIONS #44)

RLS'li tabloda Postgres leakproof olmayan koşulu güvenlik koşulundan (tenant_id) önce çalıştırmaz;
talep araması trigram index yerine kiracının bütün satırlarını okuyordu (100k talepte 120 ms → 3 ms).
Güvenlik: texticlike sadece desen bozuksa hata verir; desen sorgudan gelir, satır verisi mesaja girmez.
Superuser ister; yönetilen Postgres'te (RDS vb.) izin verilmeyebilir: canlıya alma kararında kontrol.

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
"""
from typing import Sequence, Union

from alembic import op

revision: str = "b8c9d0e1f2a3"
down_revision: Union[str, Sequence[str], None] = "a7b8c9d0e1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER FUNCTION texticlike(text, text) LEAKPROOF")


def downgrade() -> None:
    op.execute("ALTER FUNCTION texticlike(text, text) NOT LEAKPROOF")
