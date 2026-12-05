"""Ortak test fixture'ları.

db: Her test seed verisini kendi transaction'ında yükler, sonunda geri alır (rollback).
    Geliştirme veritabanındaki veri değişmez. Postgres yoksa test atlanır.
client: Uygulamanın session bağımlılığını bu test session'ına bağlar; böylece
    API'den yapılan değişiklik testin geri kalanında görünür, test bitince silinir.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.db import engine
from seed.generate import generate
from seed.load import load

_DATA = generate()


@pytest.fixture
def db():
    try:
        conn = engine.connect()
    except OperationalError:
        pytest.skip("Postgres yok: docker compose up -d")
    trans = conn.begin()
    # create_savepoint: session.commit() dış transaction'ı değil, bir savepoint'i kapatır.
    # Böylece uygulamanın commit'i gerçek gibi çalışır ama testin sonunda hepsi geri alınır.
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    load(session, _DATA)
    # Yüklemeyi kalıcılaştır (dış transaction içinde). Commit etmezsek bir istek hata verip
    # rollback yaptığında seed de geri alınır ve test geliştirme DB'sindeki veriyle sürer.
    session.commit()
    yield session
    session.close()
    trans.rollback()
    conn.close()


@pytest.fixture
def client(db):
    from app.api.deps import get_session
    from app.main import app

    def test_session():
        # Gerçek get_session ile aynı davranış: başarıda commit, hatada rollback.
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise

    app.dependency_overrides[get_session] = test_session
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
