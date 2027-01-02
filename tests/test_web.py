"""HTML hata sayfası ve test verisinin temeli."""


def test_missing_page_404_html(client):
    r = client.get("/olmayan-sayfa")
    assert r.status_code == 404 and "text/html" in r.headers["content-type"]
    assert "bulunamadı" in r.text.lower() and 'href="/app"' in r.text


def test_api_404_still_json(client):
    r = client.get("/api/v1/olmayan")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


def test_fixture_seed_is_committed(db):
    # Seed yüklemesi commit edilmemişse ilk hata/rollback onu da geri alır ve test
    # oturum başındaki veriyle sürer. Bekleyen transaction olmamalı.
    assert not db.in_transaction()
