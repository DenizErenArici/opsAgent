"""Her yabancı anahtar sütununa kendi index'i (Aşama 6a ölçümü)

Postgres yabancı anahtar sütununa index açmaz. Satır silinince (CASCADE, SET NULL ya da 'başka satır
bağlı mı' kontrolü) bağlı tabloyu bu sütunla arar; sütun bir index'in ilk sütunu değilse tablo baştan
sona taranır. Mevcut (tenant_id, ticket_id) gibi index'ler 'ticket_id = ?' aramasına yaramıyor
(Postgres 17'de skip scan yok). Ölçüm (saas verisi, 2M mesaj): tek demo şirketini silmek 13,2 sn.
Test: tests/test_demo_clone.py::test_every_foreign_key_has_leading_index.

Not: CREATE INDEX tablo yazmalarını kısa süre kilitler (2M satırda birkaç saniye). Canlı veride
CONCURRENTLY ile ve transaction dışında açılmalı.

Revision ID: f3c4d5e6f7a8
Revises: f2b3c4d5e6f7
"""
from typing import Sequence, Union

from alembic import op

revision: str = "f3c4d5e6f7a8"
down_revision: Union[str, Sequence[str], None] = "f2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEXES = [  # (tablo, sütun)
    ("ticket_messages", "ticket_id"), ("tickets", "customer_id"), ("subscriptions", "customer_id"),
    ("subscriptions", "plan_id"), ("agent_runs", "target_ticket_id"), ("widget_submissions", "ticket_id"),
    ("pending_actions", "run_id"), ("agent_steps", "tenant_id"), ("jobs", "tenant_id"),
    ("auth_sessions", "tenant_id"), ("auth_sessions", "user_id"), ("api_keys", "tenant_id"),
    ("memberships", "tenant_id"), ("webhook_endpoints", "tenant_id"),
]


def upgrade() -> None:
    for table, col in INDEXES:
        op.create_index(f"ix_fk_{table}_{col}", table, [col])


def downgrade() -> None:
    for table, col in INDEXES:
        op.drop_index(f"ix_fk_{table}_{col}", table_name=table)
