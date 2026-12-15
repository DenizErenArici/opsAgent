"""Ortak test fixture'ları.

db: Her test seed verisini kendi transaction'ında yükler, sonunda geri alır (rollback).
    Geliştirme veritabanındaki veri değişmez. Postgres yoksa test atlanır.
client: Uygulamanın session bağımlılığını bu test session'ına bağlar; böylece
    API'den yapılan değişiklik testin geri kalanında görünür, test bitince silinir.
"""
import os
from contextlib import contextmanager

# Testler asla gerçek modeli çağırmasın (kota/ağ); .env'de gemini seçili olsa bile.
# load_dotenv var olan değişkeni ezmez, bu yüzden app import edilmeden önce ayarlanır.
os.environ["AGENT_MODEL"] = "mock"
os.environ["SKILLS_DIR"] = os.path.join(os.path.dirname(__file__), "_no_skills")  # skills/ git dışı: testler ona bağlı olmasın
os.environ["RERANK_MODEL"] = ""  # .env'de açık olsa da testler Ollama'ya gitmez
os.environ["INJECTION_MODEL"] = ""  # injection sınıflandırıcı da aynı sebeple kapalı
os.environ["NAME_NER_MODEL"] = ""  # ad bulucu model katmanı kapalı (kural katmanı açık)
os.environ["ANSWERABLE_MIN"] = ""  # kapı testlerde açıkça monkeypatch ile açılır
os.environ["EMBEDDER"] = "fake"  # gerçek embedding modeli (~1,2 GB) testlerde yüklenmez

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import psycopg  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import DATABASE_URL  # noqa: E402
from app.core.db import engine  # noqa: E402
from seed.generate import generate  # noqa: E402
from seed.load import load  # noqa: E402

_DATA = generate()


@pytest.fixture(scope="session")
def postgres():
    """Bağlantı bir kez, kısa zaman aşımıyla denenir. Başarısızsa pytest bu atlamayı önbelleğe alır:
    sonraki bütün DB testleri anında atlanır (her test ayrı ayrı saniyelerce beklemez)."""
    try:
        with psycopg.connect(DATABASE_URL.replace("+psycopg", ""), connect_timeout=3):
            pass
    except psycopg.OperationalError:
        pytest.skip("Postgres yok: docker compose up -d")


@pytest.fixture
def db(postgres):
    conn = engine.connect()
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


@pytest.fixture
def scope(db):
    """Worker'ın beklediği session kapsamı; test session'ında commit = savepoint."""
    @contextmanager
    def _scope():
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
    return _scope


@pytest.fixture
def drain(scope):
    """Kuyruktaki işleri bitene kadar çalıştırır (gerçekte bunu worker süreci yapar)."""
    from app import worker

    def _drain() -> int:
        n = 0
        while worker.run_once(scope):
            n += 1
        return n
    return _drain
