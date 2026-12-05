"""Müşteri ve aktif planı."""
import pytest

from app.core.errors import NotFoundError
from app.services import customers as customers_service


def test_get_customer_with_active_plan(client, db):
    r = client.get("/api/v1/customers/1")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["id"] == 1 and data["email"].endswith("@example.com")
    _, plan = customers_service.get_customer_with_plan(db, 1)
    assert data["plan"]["code"] == plan.code


def test_get_customer_404(client):
    r = client.get("/api/v1/customers/9999")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


def test_customer_service_raises_not_found(db):
    with pytest.raises(NotFoundError):
        customers_service.get_customer_with_plan(db, 9999)


def test_plan_split_via_service(db):
    # Seed 120/60/20: servis aktif aboneliği doğru seçiyor mu (eski satırlara bakmadan)?
    codes = [customers_service.get_customer_with_plan(db, i)[1].code for i in range(1, 201)]
    assert codes.count("STARTER") == 120 and codes.count("ENTERPRISE") == 20
