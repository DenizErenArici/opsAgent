"""Aşama 6a: kiracı türü, kayıt kodları, davetler, şirket/üyelik fonksiyonları, tenant_id CASCADE

Uygulama rolü tenants/users/memberships'e yazmaz: yazma sadece aşağıdaki SECURITY DEFINER fonksiyonlarda
(sahibin yetkisiyle, tek amaçlı; uygulamaya sadece EXECUTE). Kimlik argümandan değil oturum ayarından
(app.tenant_id, app.user_id); kayıt/davette e-posta argümanı servis kodu doğruladıktan sonra gelir.
Hata = RAISE ... ERRCODE 'P0001', mesaj sabit kod (app/services/tenant_fns.py Türkçe mesaja çevirir).
Kiracı silinince verisi de gider: kiracıya bağlı her tenant_id yabancı anahtarı ON DELETE CASCADE
(sırayla silme yeni tablo eklenince unutulurdu; spec "kurucuya bırakılanlar").

Revision ID: f1a2b3c4d5e6
Revises: e6f7a8b9c0d1
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "e6f7a8b9c0d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::int"
USER_ID = "NULLIF(current_setting('app.user_id', true), '')::int"
DEFINER = "LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp"

FUNCTIONS = {
    # İç yardımcı (uygulamaya açılmaz): e-postanın kullanıcısı, yoksa açılır. ON CONFLICT: eşzamanlı iki
    # açılış unique lower(email) index'inde çakışmasın.
    "_user_for(p_email text)": f"""
RETURNS int {DEFINER} AS $$
DECLARE v_email text := lower(trim(p_email)); v_uid int;
BEGIN
  INSERT INTO users (email, name) VALUES (v_email, split_part(v_email, '@', 1))
  ON CONFLICT ((lower(email))) DO NOTHING;
  SELECT id INTO v_uid FROM users WHERE lower(email) = v_email;
  RETURN v_uid;
END $$""",
    "create_tenant(p_email text, p_name text, p_description text, p_kind text)": f"""
RETURNS TABLE(tenant_id int, user_id int) {DEFINER} AS $$
DECLARE v_base text; v_slug text; v_n int := 1; v_tid int; v_uid int;
BEGIN
  IF p_kind IS NULL OR p_kind NOT IN ('SIGNUP', 'DEMO') THEN
    RAISE EXCEPTION 'bad_kind' USING ERRCODE = 'P0001';
  END IF;
  -- Slug denetimi ile ekleme arasında başkası aynı adı almasın (okuyucuları engellemez).
  LOCK TABLE tenants IN EXCLUSIVE MODE;
  IF p_kind = 'DEMO' THEN
    v_slug := 'demo-' || substr(md5(gen_random_uuid()::text), 1, 8);
  ELSE
    -- translate önce: 'İ' küçültülünce 'i̇' (noktalı) olurdu.
    v_base := left(trim(both '-' from regexp_replace(
      lower(translate(p_name, 'çğıöşüÇĞİÖŞÜâîû', 'cgiosuCGIOSUaiu')), '[^a-z0-9]+', '-', 'g')), 60);
    IF v_base = '' THEN v_base := 'sirket'; END IF;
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
END $$""",
    "invite_lookup(p_token_hash text)": """
RETURNS TABLE(tenant_id int, tenant_name text, email text, role text, state text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT i.tenant_id, t.name::text, i.email::text, i.role::text,
         CASE WHEN i.revoked_at IS NOT NULL THEN 'revoked' WHEN i.accepted_at IS NOT NULL THEN 'used'
              WHEN i.expires_at <= now() THEN 'expired' ELSE 'ok' END
  FROM invites i JOIN tenants t ON t.id = i.tenant_id WHERE i.token_hash = p_token_hash
$$""",
    "accept_invite(p_token_hash text, p_email text)": f"""
RETURNS TABLE(tenant_id int, user_id int) {DEFINER} AS $$
DECLARE v invites%ROWTYPE; v_uid int;
BEGIN
  -- Kilit: aynı davet iki sekmede kabul edilirse ikincisi bekler, sonra 'kullanılmış' görür.
  SELECT * INTO v FROM invites i WHERE i.token_hash = p_token_hash FOR UPDATE;
  IF NOT FOUND OR v.revoked_at IS NOT NULL OR v.accepted_at IS NOT NULL OR v.expires_at <= now()
     OR lower(trim(p_email)) <> v.email THEN
    RAISE EXCEPTION 'invite_invalid' USING ERRCODE = 'P0001';
  END IF;
  v_uid := _user_for(p_email);
  -- Zaten üyeyse rolü değişmez (davet rol yükseltme yolu olmasın).
  INSERT INTO memberships (user_id, tenant_id, role) VALUES (v_uid, v.tenant_id, v.role)
  ON CONFLICT ON CONSTRAINT uq_memberships_user_tenant DO NOTHING;  -- kolon adları OUT parametreleriyle çakışır
  UPDATE invites SET accepted_at = now() WHERE id = v.id;
  RETURN QUERY SELECT v.tenant_id, v_uid;
END $$""",
    "team_members()": f"""
RETURNS TABLE(user_id int, email text, role text, joined_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT u.id, u.email::text, m.role::text, m.created_at FROM memberships m JOIN users u ON u.id = m.user_id
  WHERE m.tenant_id = {TENANT}
    AND EXISTS (SELECT 1 FROM memberships c WHERE c.tenant_id = m.tenant_id AND c.user_id = {USER_ID})
  ORDER BY m.created_at, u.id
$$""",
    # Ortak kontrol: çağıran bu kiracıda OWNER mı; kiracının üyelik satırları kilitlenir (eşzamanlı iki
    # düşürme son sahibi sıfıra indirmesin).
    "_owner_lock()": f"""
RETURNS int {DEFINER} AS $$
DECLARE v_t int := {TENANT}; v_me int := {USER_ID};
BEGIN
  PERFORM 1 FROM memberships m WHERE m.tenant_id = v_t FOR UPDATE;
  IF v_t IS NULL OR NOT EXISTS (SELECT 1 FROM memberships m WHERE m.tenant_id = v_t AND m.user_id = v_me
                                AND m.role = 'OWNER') THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = 'P0001';
  END IF;
  RETURN v_t;
END $$""",
    "set_member_role(p_user_id int, p_role text)": f"""
RETURNS void {DEFINER} AS $$
DECLARE v_t int := _owner_lock(); v_cur text;
BEGIN
  IF p_role IS NULL OR p_role NOT IN ('OWNER', 'APPROVER', 'AGENT', 'VIEWER') THEN
    RAISE EXCEPTION 'bad_role' USING ERRCODE = 'P0001';
  END IF;
  SELECT m.role INTO v_cur FROM memberships m WHERE m.tenant_id = v_t AND m.user_id = p_user_id;
  IF NOT FOUND THEN RAISE EXCEPTION 'not_member' USING ERRCODE = 'P0001'; END IF;
  IF v_cur = 'OWNER' AND p_role <> 'OWNER'
     AND (SELECT count(*) FROM memberships m WHERE m.tenant_id = v_t AND m.role = 'OWNER') = 1 THEN
    RAISE EXCEPTION 'last_owner' USING ERRCODE = 'P0001';
  END IF;
  UPDATE memberships m SET role = p_role WHERE m.tenant_id = v_t AND m.user_id = p_user_id;
END $$""",
    "remove_member(p_user_id int)": f"""
RETURNS void {DEFINER} AS $$
DECLARE v_t int := _owner_lock(); v_cur text;
BEGIN
  IF p_user_id = {USER_ID} THEN RAISE EXCEPTION 'self' USING ERRCODE = 'P0001'; END IF;
  SELECT m.role INTO v_cur FROM memberships m WHERE m.tenant_id = v_t AND m.user_id = p_user_id;
  IF NOT FOUND THEN RAISE EXCEPTION 'not_member' USING ERRCODE = 'P0001'; END IF;
  IF v_cur = 'OWNER' AND (SELECT count(*) FROM memberships m WHERE m.tenant_id = v_t AND m.role = 'OWNER') = 1 THEN
    RAISE EXCEPTION 'last_owner' USING ERRCODE = 'P0001';
  END IF;
  DELETE FROM memberships m WHERE m.tenant_id = v_t AND m.user_id = p_user_id;
  -- Çıkarılan kişinin bu şirketteki açık oturumları da biter (bir sonraki istekte erişim kalmasın).
  UPDATE auth_sessions a SET revoked_at = now()
  WHERE a.user_id = p_user_id AND a.tenant_id = v_t AND a.revoked_at IS NULL;
END $$""",
}
PUBLIC_FNS = ["create_tenant(text, text, text, text)", "invite_lookup(text)", "accept_invite(text, text)",
              "team_members()", "set_member_role(int, text)", "remove_member(int)"]


def upgrade() -> None:
    op.add_column("tenants", sa.Column("kind", sa.String(16), nullable=False, server_default="SEED"))
    op.create_check_constraint("ck_tenants_kind", "tenants", "kind IN ('SEED', 'SIGNUP', 'DEMO', 'TEMPLATE')")

    op.create_table(
        "signup_codes",  # platform tablosu (kiracı yok, RLS yok): kod doğrulanana kadar şirket açılmaz
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("company_name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_signup_codes_email_created", "signup_codes", ["email", "created_at"])
    op.execute("GRANT SELECT, INSERT, UPDATE ON signup_codes TO opsagent_app")
    op.execute("GRANT USAGE ON SEQUENCE signup_codes_id_seq TO opsagent_app")

    op.create_table(
        "invites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False,
                  server_default=sa.text(TENANT)),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("invited_by", sa.String(254), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("role IN ('OWNER', 'APPROVER', 'AGENT', 'VIEWER')", name="ck_invites_role"),
    )
    op.create_index("ix_invites_tenant_email", "invites", ["tenant_id", "email"])
    op.execute("GRANT SELECT, INSERT, UPDATE ON invites TO opsagent_app")
    op.execute("GRANT USAGE ON SEQUENCE invites_id_seq TO opsagent_app")
    op.execute("ALTER TABLE invites ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON invites USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})")

    # tenants(id)'ye bağlı tenant_id anahtarlarını katalogdan bul, CASCADE değilse yeniden kur.
    op.execute("""
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT c.conname, c.conrelid::regclass AS tbl FROM pg_constraint c
           JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
           WHERE c.contype = 'f' AND c.confrelid = 'tenants'::regclass AND a.attname = 'tenant_id'
             AND c.confdeltype <> 'c'
  LOOP
    EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', r.tbl, r.conname);
    EXECUTE format('ALTER TABLE %s ADD CONSTRAINT %I FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE',
                   r.tbl, r.conname);
  END LOOP;
END $$""")

    for sig, body in FUNCTIONS.items():
        op.execute(f"CREATE FUNCTION {sig} {body}")
        name = sig.split("(")[0]
        types = ", ".join(p.split()[-1] for p in sig[sig.index("(") + 1:-1].split(",") if p.strip())
        op.execute(f"REVOKE ALL ON FUNCTION {name}({types}) FROM PUBLIC")
    for fn in PUBLIC_FNS:
        op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO opsagent_app")


def downgrade() -> None:
    for fn in [*PUBLIC_FNS, "_owner_lock()", "_user_for(text)"]:
        op.execute(f"DROP FUNCTION IF EXISTS {fn}")
    op.drop_table("invites")
    op.drop_table("signup_codes")
    op.drop_constraint("ck_tenants_kind", "tenants")
    op.drop_column("tenants", "kind")
    # tenant_id CASCADE geri alınmaz: veri kaybı riski yok, sadece silme davranışı.
