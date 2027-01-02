"""Ortak test fixture'ları.

db: Her test seed verisini kendi transaction'ında yükler, sonunda geri alır (rollback).
    Ayrı veritabanında (<ad>_test, tests/testdb.py) koşar. Postgres yoksa test atlanır (CI'da hata).
client: Uygulamanın session bağımlılığını bu test session'ına bağlar; böylece
    API'den yapılan değişiklik testin geri kalanında görünür, test bitince silinir.
"""
import os
from contextlib import contextmanager

from dotenv import dotenv_values

from tests.testdb import prepare, require_test_db, to_test_url

# Testler geliştirme DB'sinde değil <ad>_test'te koşar (DECISIONS #68). Adresler app import edilmeden önce
# değişir. dotenv_values ortama yazmaz: .env'deki diğer değerler (SECRET_KEY...) testlere sızmasın.
_env = {**dotenv_values(), **os.environ}
for _key in ("DATABASE_URL", "OWNER_DATABASE_URL"):
    _url = _env.get(f"TEST_{_key}") or (to_test_url(_env[_key]) if _env.get(_key) else None)
    if _url:  # yoksa app.core.config açık hatayla durur
        require_test_db(_url)
        os.environ[_key] = _url

# Testler asla gerçek modeli çağırmasın (kota/ağ); .env'de gemini seçili olsa bile.
# load_dotenv var olan değişkeni ezmez, bu yüzden app import edilmeden önce ayarlanır.
os.environ["AGENT_MODEL"] = "mock"
os.environ["SUPERVISOR_MODEL"] = "mock"  # .env'de ollama/gemini olsa da testler gerçek denetleyiciye gitmez
os.environ["SKILLS_DIR"] = os.path.join(os.path.dirname(__file__), "_no_skills")  # skills/ git dışı: testler ona bağlı olmasın
os.environ["ALLOWED_HOSTS"] = "127.0.0.1,localhost,testserver"  # TestClient host'u; üretim kodunda yok
os.environ["RERANK_MODEL"] = ""  # .env'de açık olsa da testler Ollama'ya gitmez
os.environ["SEVERITY_MODEL"] = ""
os.environ["INJECTION_MODEL"] = ""  # injection sınıflandırıcı da aynı sebeple kapalı
os.environ["NAME_NER_MODEL"] = ""  # ad bulucu model katmanı kapalı (kural katmanı açık)
os.environ["ANSWERABLE_MIN"] = ""  # kapı testlerde açıkça monkeypatch ile açılır
os.environ.setdefault("SECRET_KEY", "test-secret-key")  # giriş kodu HMAC anahtarı (CI'da .env yok)
os.environ["MAILER"] = "fake"  # giriş kodu testlerde app.core.mailer._fake listesine düşer
os.environ["WEBHOOK_ALLOW_HTTP_LOCAL"] = ""  # .env'de açık olsa da testler sadece https kabul eder
os.environ["EGRESS_ALLOW_HTTP_LOCAL"] = ""
os.environ["EMBEDDER"] = "fake"  # gerçek embedding modeli (~1,2 GB) testlerde yüklenmez

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import psycopg  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from seed.facts import DEFTERIX_MEMBERS, DEFTERIX_TENANT  # noqa: E402
from seed.generate import generate  # noqa: E402
from seed.load import TenantSeed, load  # noqa: E402
from seed.rezervix import REZERVIX_MEMBERS, REZERVIX_TENANT, generate_rezervix  # noqa: E402

_DEFTERIX = generate()
# İki kiracı: testler kiracı 1 (Defterix) olarak koşar; Rezervix verisi yalıtımın görünmemesi gereken tarafı.
_DATA = [TenantSeed(DEFTERIX_TENANT, _DEFTERIX, DEFTERIX_MEMBERS),
         TenantSeed(REZERVIX_TENANT, generate_rezervix(42, _DEFTERIX.customers[0]["email"]), REZERVIX_MEMBERS)]


@pytest.fixture(scope="session")
def postgres():
    """Bağlantı bir kez, kısa zaman aşımıyla denenir. Başarısızsa pytest bu atlamayı önbelleğe alır:
    sonraki bütün DB testleri anında atlanır (her test ayrı ayrı saniyelerce beklemez)."""
    try:
        prepare(os.environ["OWNER_DATABASE_URL"])  # test DB'si yoksa kurar, migration'ı head'e çeker
    except psycopg.OperationalError:
        if os.environ.get("CI"):
            raise  # CI'da atlamak yeşil görünürdü: veritabanı yoksa kırmızı olmalı
        pytest.skip("Postgres yok: docker compose up -d")
    # Commit'li küçük seed: ikinci gerçek bağlantı açan testler (kilit, RLS) db fixture'ının geri alınan
    # verisini göremez. Yarıda kesilen koşunun artıkları da burada temizlenir (load TRUNCATE ile başlar).
    from app.core.db import require_owner_engine
    from app.core.tenancy import set_tenant
    with Session(require_owner_engine()) as s:
        set_tenant(s, 1)
        load(s, _DATA)
        s.commit()


@pytest.fixture
def owner_conn(postgres):
    """Tablo sahibi (ops) bağlantısı: katalog sorguları ve RLS'siz kontrol. Sonunda rollback."""
    from app.core.db import require_owner_engine
    conn = require_owner_engine().connect()
    trans = conn.begin()
    yield conn
    trans.rollback()
    conn.close()


@pytest.fixture
def owner_session(owner_conn):
    """Sahip rolüyle ORM oturumu (RLS'siz): ORM filtresini tek başına sınamak için."""
    session = Session(bind=owner_conn, join_transaction_mode="create_savepoint")
    yield session
    session.close()


@pytest.fixture
def tenant2(postgres):
    """İkinci örnek kiracı satırı (kalıcı; seed de aynı satırı yazar). Veri içermeyebilir."""
    from sqlalchemy import text as _text

    from app.core.db import require_owner_engine
    with require_owner_engine().begin() as c:
        c.execute(_text("INSERT INTO tenants (id, slug, name, description) VALUES (2, 'rezervix', "
                        "'Rezervix', 'kuaför, klinik ve stüdyolar için online randevu yazılımı') "
                        "ON CONFLICT (id) DO NOTHING"))
    return 2


@pytest.fixture
def db(postgres):
    from app.core.db import require_owner_engine
    from app.core.tenancy import set_tenant
    # Veri tablo sahibiyle yüklenir (TRUNCATE uygulama rolünde yok: RLS'i atlar), sonra aynı
    # transaction'da uygulama rolüne geçilir: testin kendisi RLS altında, kiracı 1 olarak koşar.
    conn = require_owner_engine().connect()
    trans = conn.begin()
    # create_savepoint: session.commit() dış transaction'ı değil, bir savepoint'i kapatır.
    # Böylece uygulamanın commit'i gerçek gibi çalışır ama testin sonunda hepsi geri alınır.
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    set_tenant(session, 1)  # tenant_id varsayılanı bu ayardan dolar
    load(session, _DATA)
    # Yüklemeyi kalıcılaştır (dış transaction içinde). Commit etmezsek bir istek hata verip
    # rollback yaptığında seed de geri alınır ve test oturum başındaki veriyle sürer.
    session.commit()
    conn.execute(text("SET LOCAL ROLE opsagent_app"))  # dış transaction bitince düşer
    yield session
    session.close()
    trans.rollback()
    conn.close()


_ROLE_EMAIL = {"OWNER": "sahip@example.com", "APPROVER": "onay@example.com",
               "AGENT": "temsilci@example.com", "VIEWER": "izleyici@example.com"}


def _principal_override(db):
    """Girişi atlar: seed kullanıcısı, kiracı 1. Rol test istemcisinin X-Test-Role başlığından
    (as_role); yoksa OWNER. Kiracı burada kurulmaz: db zaten kiracı 1, bazı testler bilerek değiştirir."""
    from fastapi import Request

    from app.core.auth import Principal
    from app.models.enums import Role

    def test_session(request: Request):
        role = Role(request.headers.get("x-test-role", "OWNER"))
        email = _ROLE_EMAIL[role]
        from app.services.auth import active_user
        user_id = active_user(db, email).id  # users RLS altında: servis kimliği kurar
        db.execute(text("SELECT set_config('app.user_id', :v, true)"), {"v": str(user_id)})  # load_session gibi
        request.state.principal = Principal(1, role, user_id, None, email, None, "Defterix",
                                            request.headers.get("x-test-kind", "SEED"))  # kiracı türü kuralları için
        from app.services.audit import set_actor
        set_actor(db, email, user_id)  # gerçek bind_principal gibi: denetim kaydının "kim"i
        yield from _db_session_override(db)()
    return test_session


@pytest.fixture
def client(db):
    from app.api.deps import check_csrf, get_session
    from app.main import app

    app.dependency_overrides[get_session] = _principal_override(db)
    # CSRF ayrı test edilir (test_web_security, gerçek oturumla); buradaki testler panel davranışına bakar.
    app.dependency_overrides[check_csrf] = lambda: None
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def as_role(client):
    """as_role(Role.VIEWER) -> o rolle istek atan istemci (kiracı 1, seed kullanıcısı)."""
    from app.main import app

    clients = []

    def make(role):
        c = TestClient(app, headers={"x-test-role": str(role)})
        clients.append(c)
        return c
    yield make
    for c in clients:
        c.close()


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


def _db_session_override(db):
    def test_session():
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
    return test_session


@pytest.fixture
def anon_client(db):
    """Giriş yapmamış tarayıcı. https: oturum çerezi Secure (httpx onu http'de göndermez)."""
    from fastapi import Request

    from app.api.deps import get_public_session, get_session
    from app.core.auth import bind_principal
    from app.main import app

    app.dependency_overrides[get_public_session] = _db_session_override(db)

    def real_auth(request: Request):  # gerçek kimlik çözümü, test transaction'ında
        bind_principal(db, request)
        yield from _db_session_override(db)()
    app.dependency_overrides[get_session] = real_auth
    with TestClient(app, base_url="https://testserver") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def mailer():
    """Sahte göndericinin kutusu (MAILER=fake); her test boş başlar."""
    from app.core import mailer as mailer_mod

    mailer_mod._fake.sent.clear()
    return mailer_mod._fake


@pytest.fixture
def as_owner(db):
    """Test içinde kısa süre tablo sahibi olarak yazmak için (uygulama rolünün yetkisi olmayan
    users/memberships). Aynı transaction: test sonunda yine geri alınır."""
    @contextmanager
    def _owner():
        db.execute(text("RESET ROLE"))
        try:
            yield db
        finally:
            db.execute(text("SET LOCAL ROLE opsagent_app"))
    return _owner
