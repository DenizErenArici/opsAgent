"""React panelin sunumu (app/web/spa.py): dosya varsa dosya, yoksa index.html; klasör dışı okunmaz."""
import pytest

from app.web import spa


@pytest.fixture
def dist(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<div id=root></div>", encoding="utf-8")
    (tmp_path / "landing.html").write_text("<main>OpsAgent tanitim</main>", encoding="utf-8")
    (tmp_path / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path.parent / "secret.txt").write_text("gizli", encoding="utf-8")
    monkeypatch.setattr(spa, "DIST", tmp_path)
    return tmp_path


def test_client_routes_fall_back_to_index(anon_client, dist):
    r = anon_client.get("/app/tickets/12")
    assert r.status_code == 200 and "root" in r.text and "Content-Security-Policy" in r.headers


def test_root_file_served(anon_client, dist):
    assert anon_client.get("/app/favicon.svg").text == "<svg/>"


def test_no_path_traversal(anon_client, dist):
    for path in ("/app/../secret.txt", "/app/%2e%2e/secret.txt", "/app/..%2fsecret.txt"):
        assert "gizli" not in anon_client.get(path).text


def test_landing_is_public_at_root(anon_client, dist):
    # Tanıtım sayfası girişsiz açılır (veri yok, API çağırmaz); güvenlik başlıkları yine gelir.
    r = anon_client.get("/", follow_redirects=False)
    assert r.status_code == 200 and "tanitim" in r.text and "Content-Security-Policy" in r.headers
