"""Hız sınırlayıcı (Aşama 1b): Postgres sabit pencere; Redis uygulaması yol haritasında."""
from datetime import timedelta

from sqlalchemy import text

from app.core.ratelimit import PostgresRateLimiter, purge_expired


def test_rate_limit_window(db):
    rl = PostgresRateLimiter(db)
    assert [rl.hit("t:a", 3, timedelta(minutes=1)) for _ in range(4)] == [True, True, True, False]
    db.execute(text("UPDATE rate_limits SET window_start = now() - interval '2 minutes' WHERE key = 't:a'"))
    assert rl.hit("t:a", 3, timedelta(minutes=1))  # pencere doldu, sayaç sıfırlandı
    assert db.scalar(text("SELECT count FROM rate_limits WHERE key = 't:a'")) == 1


def test_rate_limit_keys_independent(db):
    rl = PostgresRateLimiter(db)
    assert rl.hit("t:a", 1, timedelta(minutes=1)) and not rl.hit("t:a", 1, timedelta(minutes=1))
    assert rl.hit("t:b", 1, timedelta(minutes=1))


def test_purge_expired(db):
    rl = PostgresRateLimiter(db)
    rl.hit("t:old", 5, timedelta(minutes=1))
    rl.hit("t:new", 5, timedelta(minutes=1))
    db.execute(text("UPDATE rate_limits SET window_start = now() - interval '2 days' WHERE key = 't:old'"))
    assert purge_expired(db, timedelta(days=1)) == 1
    assert db.scalar(text("SELECT count(*) FROM rate_limits WHERE key LIKE 't:%'")) == 1


def test_housekeeping_purges_old_rate_limits(db):
    from datetime import datetime, timezone

    from sqlalchemy import text

    from app import worker
    db.execute(text("INSERT INTO rate_limits (key, window_start, count) VALUES "
                    "('eski', now() - interval '2 days', 1), ('yeni', now(), 1)"))
    assert worker.housekeeping(db, datetime.now(timezone.utc)) == 1
    assert set(db.scalars(text("SELECT key FROM rate_limits WHERE key IN ('eski', 'yeni')"))) == {"yeni"}


def test_housekeeping_runs_at_most_hourly():
    from datetime import datetime, timedelta, timezone

    from app import worker
    calls = []
    t0 = datetime(2026, 12, 22, tzinfo=timezone.utc)
    worker._last_housekeeping = None
    assert worker.housekeeping_due(t0) and not worker.housekeeping_due(t0 + timedelta(minutes=59))
    assert worker.housekeeping_due(t0 + timedelta(minutes=61))


def test_housekeeping_purges_old_codes_sessions_and_jobs(db, as_owner):
    """Denetim (28 Aralık): eski giriş/kayıt kodları, bitmiş oturumlar ve bitmiş işler silinir; yeniler kalır."""
    from datetime import datetime, timezone

    from sqlalchemy import text

    from app import worker
    old, new = "now() - interval '40 days'", "now()"
    with as_owner() as s:
        for when, mail in ((old, "eski@example.com"), (new, "yeni@example.com")):
            s.execute(text(f"INSERT INTO login_codes (email, code_hash, expires_at, created_at) "
                           f"VALUES ('{mail}', 'h', {when}, {when})"))
            s.execute(text(f"INSERT INTO signup_codes (email, code_hash, company_name, description, expires_at, "
                           f"created_at) VALUES ('{mail}', 'h', 'X', '', {when}, {when})"))
            s.execute(text(f"INSERT INTO auth_sessions (token_hash, user_id, csrf_token, expires_at, last_seen_at, "
                           f"created_at) SELECT md5('{mail}'), min(id), 'c', {when}, {when}, {when} FROM users"))
            s.execute(text(f"INSERT INTO jobs (kind, payload, status, attempts, run_after, created_at, finished_at) "
                           f"VALUES ('temizlik-testi', '{{\"m\": \"{mail}\"}}', 'DONE', 1, {when}, {when}, {when})"))
    worker.housekeeping(db, datetime.now(timezone.utc))
    with as_owner() as s:
        for table, col in (("login_codes", "email"), ("signup_codes", "email")):
            assert set(s.scalars(text(f"SELECT {col} FROM {table} WHERE {col} IN ('eski@example.com', "
                                      "'yeni@example.com')"))) == {"yeni@example.com"}
        assert s.scalar(text("SELECT count(*) FROM auth_sessions WHERE token_hash IN "
                             "(md5('eski@example.com'), md5('yeni@example.com'))")) == 1
        assert list(s.scalars(text("SELECT payload->>'m' FROM jobs WHERE kind = 'temizlik-testi'"))) == \
            ["yeni@example.com"]
