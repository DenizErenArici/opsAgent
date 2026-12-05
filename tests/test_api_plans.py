"""Uygulama iskeleti (cevap zarfı, hata yakalayıcı) ve planlar."""
from unittest.mock import ANY

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.errors import register_error_handlers
from app.services import plans as plans_service


def test_list_plans_envelope(client):
    r = client.get("/api/v1/plans")
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True and body["error"] is None
    assert [p["code"] for p in body["data"]] == ["STARTER", "PRO", "ENTERPRISE"]
    assert body["data"][0]["monthly_price"] == "199.00"  # para string: float yuvarlaması yok
    assert body["data"][2]["invoice_limit"] is None  # Kurumsal: sınırsız


def test_unknown_route_404_envelope(client):
    r = client.get("/api/v1/yok")
    assert r.status_code == 404
    assert r.json() == {"success": False, "data": None,
                        "error": {"code": "NOT_FOUND", "message": ANY}}


def test_unhandled_error_envelope():
    # Ayrı küçük bir uygulama: gerçek uygulamaya test rotası eklememek için.
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/api/boom")
    def boom():
        raise RuntimeError("gizli iç ayrıntı")

    @app.get("/boom-page")
    def boom_page():
        raise RuntimeError("gizli iç ayrıntı")

    c = TestClient(app, raise_server_exceptions=False)
    r = c.get("/api/boom")
    assert r.status_code == 500
    body = r.json()
    assert body["success"] is False and body["error"]["code"] == "INTERNAL_ERROR"
    assert "gizli" not in r.text and "Traceback" not in r.text

    # Panel sayfası: aynı hata HTML olarak, yine ayrıntısız.
    r = c.get("/boom-page")
    assert r.status_code == 500 and "text/html" in r.headers["content-type"]
    assert "gizli" not in r.text and "Traceback" not in r.text


def test_list_plans_service(db):
    assert [p.code for p in plans_service.list_plans(db)] == ["STARTER", "PRO", "ENTERPRISE"]
