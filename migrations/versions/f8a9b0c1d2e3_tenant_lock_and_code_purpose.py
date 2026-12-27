"""Kod incelemesi (28 Aralık): create_tenant tablo kilidi yerine danışma kilidi, ayrılmış slug'lar, sahip başına
SIGNUP sınırı; giriş kodlarına amaç (LOGIN | INVITE).

- LOCK TABLE tenants IN EXCLUSIVE MODE, tenants'a FK'li her eklemeyi (talep, adım, iş, denetim) transaction
  sonuna kadar bekletiyordu (demo kopyası ~1.350 satır). pg_advisory_xact_lock sadece şirket açan çağrıları sıraya sokar.
- 'demo-sablon' (şablon), 'eval' (eval kiracısı) ve 'demo-*' (kopyalar) kayıtla alınamaz: başına 'sirket-' eklenir.
- Aynı kişi en çok 3 SIGNUP şirketine sahip olur: yeni şirket açmak günlük ajan sınırını aşma yolu olmasın.
- login_codes.purpose: davet kodu istemek aynı adresin giriş kodunu öldürmesin (önceki kodlar sadece aynı amaçta ölür).

Revision ID: f8a9b0c1d2e3
Revises: f5e6f7a8b9c0
"""
import importlib.util
from pathlib import Path
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f8a9b0c1d2e3"
down_revision: Union[str, Sequence[str], None] = "f5e6f7a8b9c0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SIG = "create_tenant(p_email text, p_name text, p_description text, p_kind text)"
DEFINER = "LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp"
SIGNUPS_PER_OWNER = 3

BODY = f"""
RETURNS TABLE(tenant_id int, user_id int) {DEFINER} AS $$
DECLARE v_base text; v_slug text; v_n int := 1; v_tid int; v_uid int;
BEGIN
  IF p_kind IS NULL OR p_kind NOT IN ('SIGNUP', 'DEMO') THEN
    RAISE EXCEPTION 'bad_kind' USING ERRCODE = 'P0001';
  END IF;
  -- Şirket açan çağrılar sıraya girer (slug denetimi ile ekleme arası, sınır sayımı); diğer yazmalar beklemez.
  PERFORM pg_advisory_xact_lock(hashtext('create_tenant'));
  IF p_kind = 'DEMO' THEN
    v_slug := 'demo-' || substr(md5(gen_random_uuid()::text), 1, 8);
  ELSE
    IF (SELECT count(*) FROM memberships m JOIN tenants t ON t.id = m.tenant_id JOIN users u ON u.id = m.user_id
        WHERE lower(u.email) = lower(trim(p_email)) AND m.role = 'OWNER' AND t.kind = 'SIGNUP')
       >= {SIGNUPS_PER_OWNER} THEN
      RAISE EXCEPTION 'signup_limit' USING ERRCODE = 'P0001';
    END IF;
    -- translate önce: 'İ' küçültülünce 'i̇' (noktalı) olurdu.
    v_base := left(trim(both '-' from regexp_replace(
      lower(translate(p_name, 'çğıöşüÇĞİÖŞÜâîû', 'cgiosuCGIOSUaiu')), '[^a-z0-9]+', '-', 'g')), 60);
    IF v_base = '' THEN
      v_base := 'sirket';
    ELSIF v_base = 'eval' OR v_base LIKE 'demo-%' THEN  -- ayrılmış: eval kiracısı, şablon, demo kopyaları
      v_base := left('sirket-' || v_base, 60);
    END IF;
    v_slug := v_base;
    WHILE EXISTS (SELECT 1 FROM tenants t WHERE t.slug = v_slug) LOOP
      v_n := v_n + 1;
      v_slug := v_base || '-' || v_n;
    END LOOP;
  END IF;
  INSERT INTO tenants (slug, name, description, kind)
  VALUES (v_slug, p_name, coalesce(p_description, ''), p_kind) RETURNING id INTO v_tid;
  v_uid := _user_for(p_email);
  INSERT INTO memberships (user_id, tenant_id, role) VALUES (v_uid, v_tid, 'OWNER');
  RETURN QUERY SELECT v_tid, v_uid;
END $$"""


def _f1_body() -> str:
    spec = importlib.util.spec_from_file_location("f1_signup", Path(__file__).with_name("f1a2b3c4d5e6_signup_invites.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.FUNCTIONS[SIG]


def upgrade() -> None:
    op.execute(f"CREATE OR REPLACE FUNCTION {SIG} {BODY}")
    op.add_column("login_codes", sa.Column("purpose", sa.String(10), nullable=False, server_default="LOGIN"))
    op.create_check_constraint("ck_login_codes_purpose", "login_codes", "purpose IN ('LOGIN', 'INVITE')")


def downgrade() -> None:
    op.drop_constraint("ck_login_codes_purpose", "login_codes", type_="check")
    op.drop_column("login_codes", "purpose")
    op.execute(f"CREATE OR REPLACE FUNCTION {SIG} {_f1_body()}")
