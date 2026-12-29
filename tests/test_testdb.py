"""Ayrı test veritabanı (tests/testdb.py): adres türetme ve güvenlik kilidi."""
import pytest
from sqlalchemy import text

from tests.testdb import require_test_db, to_test_url


def test_url_gets_test_suffix():
    assert to_test_url("postgresql://u:p@127.0.0.1:5432/opsagent") == "postgresql://u:p@127.0.0.1:5432/opsagent_test"


def test_url_already_test_is_kept():
    assert to_test_url("postgresql://u:p@h/opsagent_test") == "postgresql://u:p@h/opsagent_test"


def test_url_keeps_password_and_query():
    assert to_test_url("postgresql+psycopg://u:p%40ss@h/db?sslmode=disable") == \
        "postgresql+psycopg://u:p%40ss@h/db_test?sslmode=disable"


@pytest.mark.parametrize("url", [
    "postgresql://u:p@h/opsagent",
    "postgresql://u:p@h/opsagent_test?dbname=opsagent",  # sorgudaki dbname yoldaki adı ezer
    "postgresql+psycopg://u:p@h/opsagent_test?dbname=opsagent",
])
def test_refuses_non_test_database(url):
    with pytest.raises(RuntimeError):
        require_test_db(url)


def test_session_runs_on_test_database(db):
    assert db.execute(text("select current_database()")).scalar().endswith("_test")
