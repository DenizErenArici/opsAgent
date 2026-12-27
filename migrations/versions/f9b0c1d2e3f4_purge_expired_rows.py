"""Denetim (28 Aralık): süresi çoktan dolmuş giriş/kayıt kodları, bitmiş oturumlar ve bitmiş işler silinir.

Uygulama rolünün kimlik tablolarında DELETE yetkisi yok (en az yetki): silme tek amaçlı SECURITY DEFINER
fonksiyonda, worker saatlik temizlikte çağırır (app/worker.py::housekeeping). Kodlar 10 dk, oturumlar en çok
12 sa geçerli: 1 gün pay. Bitmiş işler 30 gün kalır (hata ayıklama ve kuyruk ölçümü için).

Revision ID: f9b0c1d2e3f4
Revises: f8a9b0c1d2e3
"""
from typing import Sequence, Union

from alembic import op

revision: str = "f9b0c1d2e3f4"
down_revision: Union[str, Sequence[str], None] = "f8a9b0c1d2e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BODY = """
RETURNS int LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE v_n int := 0; v_m int;
BEGIN
  DELETE FROM login_codes WHERE created_at < now() - interval '1 day';
  GET DIAGNOSTICS v_m = ROW_COUNT; v_n := v_n + v_m;
  DELETE FROM signup_codes WHERE created_at < now() - interval '1 day';
  GET DIAGNOSTICS v_m = ROW_COUNT; v_n := v_n + v_m;
  DELETE FROM auth_sessions WHERE expires_at < now() - interval '1 day' OR revoked_at < now() - interval '1 day';
  GET DIAGNOSTICS v_m = ROW_COUNT; v_n := v_n + v_m;
  DELETE FROM jobs WHERE status IN ('DONE', 'FAILED') AND finished_at < now() - interval '30 days';
  GET DIAGNOSTICS v_m = ROW_COUNT; v_n := v_n + v_m;
  RETURN v_n;
END $$"""


def upgrade() -> None:
    op.execute(f"CREATE FUNCTION purge_expired_rows() {BODY}")
    op.execute("REVOKE ALL ON FUNCTION purge_expired_rows() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION purge_expired_rows() TO opsagent_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS purge_expired_rows()")
