"""Demo kopyası mcp_servers'ı da kopyalar: şablondaki hazır örnek ödeme sunucusu her demoya geçer.

Fonksiyon gövdesi f2b3c4d5e6f7'den (tek kaynak); sadece kopyalanan tablo listesi değişir. Anahtarsız sunucu
kopyalanır; token modunda token kiracı+sunucu id'sinden türediği için kopyada farklı olurdu (şablonda yok).

Revision ID: f5e6f7a8b9c0
Revises: f4d5e6f7a8b9
"""
import importlib.util
from pathlib import Path
from typing import Sequence, Union

from alembic import op

revision: str = "f5e6f7a8b9c0"
down_revision: Union[str, Sequence[str], None] = "f4d5e6f7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SIG = "_clone_tenant_data(p_src int, p_dst int)"


def _f2():
    spec = importlib.util.spec_from_file_location("f2_demo", Path(__file__).with_name("f2b3c4d5e6f7_demo_tenants.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _body(tables: tuple[str, ...]) -> str:
    f2 = _f2()
    new = "ARRAY[" + ", ".join(f"'{t}'" for t in tables) + "]"
    assert f2.TABLES_SQL in f2.FUNCTIONS[SIG]
    return f2.FUNCTIONS[SIG].replace(f2.TABLES_SQL, new)


def upgrade() -> None:
    op.execute(f"CREATE OR REPLACE FUNCTION {SIG} {_body((*_f2().COPIED, 'mcp_servers'))}")


def downgrade() -> None:
    op.execute(f"CREATE OR REPLACE FUNCTION {SIG} {_body(_f2().COPIED)}")
