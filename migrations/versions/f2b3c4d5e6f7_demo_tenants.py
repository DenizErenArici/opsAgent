"""Aşama 6a: demo kiracı kopyalama (clone_demo_tenant) ve süresi dolan demoları silme (purge_demo_tenants)

Demo = TEMPLATE kiracısının (seed/demo_template.py) verisinin kopyası. Kopya Postgres içinde, tek
transaction'da: her tablo için eski id -> yeni id eşleme tablosu (geçici), yabancı anahtarlar bu
eşlemelerden. Hangi sütunun hangi tabloya bağlı olduğu katalogdan okunur: tabloya sütun eklenince
fonksiyon değişmez. pending_actions.args içindeki ticket_id/customer_id de eşlenir (JSON, anahtar değil).
Kopyalanmayanlar: denetim kaydı, webhook, widget, tarayıcı kaynağı, iş kuyruğu, davetler.

Revision ID: f2b3c4d5e6f7
Revises: f1a2b3c4d5e6
"""
from typing import Sequence, Union

from alembic import op

revision: str = "f2b3c4d5e6f7"
down_revision: Union[str, Sequence[str], None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFINER = "LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp"
COPIED = ("plans", "customers", "subscriptions", "tickets", "ticket_messages", "articles", "doc_chunks",
          "agent_runs", "agent_steps", "pending_actions")  # sıra: önce bağlanılan tablo
TABLES_SQL = "ARRAY[" + ", ".join(f"'{t}'" for t in COPIED) + "]"
# Öneri argümanındaki kimlikler: sadece sayıysa eşlenir; eşleme yoksa eski değer kalır.
ARGS_REMAP = """s.args || jsonb_strip_nulls(jsonb_build_object(
  'ticket_id', (SELECT m.new FROM map_tickets m WHERE s.args->>'ticket_id' ~ '^[0-9]+$' AND m.old = (s.args->>'ticket_id')::int),
  'customer_id', (SELECT m.new FROM map_customers m WHERE s.args->>'customer_id' ~ '^[0-9]+$' AND m.old = (s.args->>'customer_id')::int)))"""

FUNCTIONS = {
    "_clone_tenant_data(p_src int, p_dst int)": f"""
RETURNS void {DEFINER} AS $$
DECLARE
  v_tables text[] := {TABLES_SQL};
  v_t text; v_map text; v_uuid bool; v_cols text; v_sel text; v_joins text; v_i int; r record;
BEGIN
  FOREACH v_t IN ARRAY v_tables LOOP
    v_map := 'map_' || v_t;
    EXECUTE format('DROP TABLE IF EXISTS pg_temp.%I', v_map);  -- aynı transaction'da ikinci kopya
    SELECT a.atttypid = 'uuid'::regtype INTO v_uuid FROM pg_attribute a
    WHERE a.attrelid = v_t::regclass AND a.attname = 'id';
    EXECUTE format('CREATE TEMP TABLE %I ON COMMIT DROP AS SELECT id AS old, %s AS new FROM %I WHERE tenant_id = $1',
                   v_map, CASE WHEN v_uuid THEN 'gen_random_uuid()'
                               ELSE format('nextval(pg_get_serial_sequence(%L, ''id''))', v_t) END, v_t)
      USING p_src;
    v_cols := ''; v_sel := ''; v_joins := ''; v_i := 0;
    FOR r IN
      SELECT a.attname,
             (SELECT cf.relname::text FROM pg_constraint c JOIN pg_class cf ON cf.oid = c.confrelid
              WHERE c.conrelid = a.attrelid AND c.contype = 'f' AND c.conkey = ARRAY[a.attnum]
                AND cf.relname = ANY (v_tables) LIMIT 1) AS ref
      FROM pg_attribute a
      WHERE a.attrelid = v_t::regclass AND a.attnum > 0 AND NOT a.attisdropped AND a.attgenerated = ''
      ORDER BY a.attnum
    LOOP
      v_cols := v_cols || ', ' || quote_ident(r.attname);
      IF r.attname = 'id' THEN
        v_sel := v_sel || ', m.new';
      ELSIF r.attname = 'tenant_id' THEN
        v_sel := v_sel || ', $2';
      ELSIF r.ref IS NOT NULL THEN
        v_i := v_i + 1;
        v_joins := v_joins || format(' LEFT JOIN %I j%s ON j%s.old = s.%I', 'map_' || r.ref, v_i, v_i, r.attname);
        v_sel := v_sel || format(', j%s.new', v_i);
      ELSIF v_t = 'pending_actions' AND r.attname = 'args' THEN
        v_sel := v_sel || ', ' || $q${ARGS_REMAP}$q$;
      ELSE
        v_sel := v_sel || ', s.' || quote_ident(r.attname);
      END IF;
    END LOOP;
    EXECUTE format('INSERT INTO %I (%s) SELECT %s FROM %I s JOIN %I m ON m.old = s.id%s WHERE s.tenant_id = $1',
                   v_t, substr(v_cols, 3), substr(v_sel, 3), v_t, v_map, v_joins)
      USING p_src, p_dst;
  END LOOP;
END $$""",
    # Sınır kontrolü ile ekleme arasında başka istek araya girmesin: işlem kilidi (commit'te bırakılır).
    "clone_demo_tenant(p_email text, p_max int)": f"""
RETURNS TABLE(tenant_id int, user_id int) {DEFINER} AS $$
DECLARE v_tpl int; v_n int; v_name text; v_desc text; v_tid int; v_uid int;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('demo'));
  IF (SELECT count(*) FROM tenants t WHERE t.kind = 'DEMO') >= p_max THEN
    RAISE EXCEPTION 'demo_full' USING ERRCODE = 'P0001';
  END IF;
  SELECT count(*), min(t.id) INTO v_n, v_tpl FROM tenants t WHERE t.kind = 'TEMPLATE';
  IF v_n <> 1 THEN
    RAISE EXCEPTION 'no_template' USING ERRCODE = 'P0001';
  END IF;
  SELECT t.name, t.description INTO v_name, v_desc FROM tenants t WHERE t.id = v_tpl;
  SELECT c.tenant_id, c.user_id INTO v_tid, v_uid FROM create_tenant(p_email, v_name, v_desc, 'DEMO') c;
  PERFORM _clone_tenant_data(v_tpl, v_tid);
  RETURN QUERY SELECT v_tid, v_uid;
END $$""",
    # Sadece DEMO. Verisi CASCADE ile gider; başka üyeliği kalmayan demo kullanıcıları da silinir.
    "purge_demo_tenants(p_ttl interval)": f"""
RETURNS int {DEFINER} AS $$
DECLARE v_n int;
BEGIN
  WITH d AS (DELETE FROM tenants t WHERE t.kind = 'DEMO' AND t.created_at < now() - p_ttl RETURNING 1)
  SELECT count(*) INTO v_n FROM d;
  DELETE FROM users u WHERE u.email LIKE '%@demo.invalid'
    AND NOT EXISTS (SELECT 1 FROM memberships m WHERE m.user_id = u.id);
  RETURN v_n;
END $$""",
}
PUBLIC_FNS = ["clone_demo_tenant(text, int)", "purge_demo_tenants(interval)"]


def upgrade() -> None:
    for sig, body in FUNCTIONS.items():
        op.execute(f"CREATE FUNCTION {sig} {body}")
        name = sig.split("(")[0]
        types = ", ".join(p.split()[-1] for p in sig[sig.index("(") + 1:-1].split(","))
        op.execute(f"REVOKE ALL ON FUNCTION {name}({types}) FROM PUBLIC")
    for fn in PUBLIC_FNS:
        op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO opsagent_app")


def downgrade() -> None:
    for fn in [*PUBLIC_FNS, "_clone_tenant_data(int, int)"]:
        op.execute(f"DROP FUNCTION IF EXISTS {fn}")
