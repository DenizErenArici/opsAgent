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
