"""Mail iletme (DECISIONS #78): kiracının iletme kuralları ve e-postayla gelen talep.

mail_rules: konu açıklaması + alıcılar; adresleri sadece insan yazar, ajan kuralı adıyla seçer.
tickets.channel MAIL; tickets.mail_message_id: aynı mail ikinci kez gelirse ikinci talep açılmaz.
Demo kopyası mail_rules'u da kopyalar (gövde f2b3c4d5e6f7'den, f5e6f7a8b9c0 gibi sadece tablo listesi değişir).

Revision ID: fd2e3f4a5b6c
Revises: fc1d2e3f4a5b
"""
import importlib.util
from pathlib import Path
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "fd2e3f4a5b6c"
down_revision: Union[str, Sequence[str], None] = "fc1d2e3f4a5b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::int"
CHANNELS = "channel IN ('SEED', 'PANEL', 'WIDGET'{})"


def _clone(*extra: str) -> None:
    spec = importlib.util.spec_from_file_location("f5_clone", Path(__file__).with_name("f5e6f7a8b9c0_clone_mcp_servers.py"))
    f5 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(f5)
    op.execute(f"CREATE OR REPLACE FUNCTION {f5.SIG} {f5._body((*f5._f2().COPIED, 'mcp_servers', *extra))}")


def _channels(extra: str) -> None:
    op.drop_constraint("ck_ticketchannel", "tickets", type_="check")
    op.create_check_constraint("ck_ticketchannel", "tickets", CHANNELS.format(extra))


def upgrade() -> None:
    op.create_table(
        "mail_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False,
                  server_default=sa.text(TENANT)),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("recipients", JSONB(), nullable=False),
        sa.Column("cc", JSONB(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("tenant_id", "name", name="uq_mail_rules_tenant_name"),
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON mail_rules TO opsagent_app")
    op.execute("GRANT USAGE ON SEQUENCE mail_rules_id_seq TO opsagent_app")
    op.execute("ALTER TABLE mail_rules ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON mail_rules USING (tenant_id = {TENANT}) "
               f"WITH CHECK (tenant_id = {TENANT})")
    op.add_column("tickets", sa.Column("mail_message_id", sa.String(300)))
    op.create_index("uq_tickets_mail_message_id", "tickets", ["tenant_id", "mail_message_id"], unique=True,
                    postgresql_where=sa.text("mail_message_id IS NOT NULL"))
    _channels(", 'MAIL'")
    _clone("mail_rules")


def downgrade() -> None:
    _clone()
    op.execute("UPDATE tickets SET channel = 'PANEL' WHERE channel = 'MAIL'")
    _channels("")
    op.drop_index("uq_tickets_mail_message_id", "tickets")
    op.drop_column("tickets", "mail_message_id")
    op.drop_table("mail_rules")
