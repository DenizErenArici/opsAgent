"""Aşama 5b Task 3: Ayarlar > Widget API'si (sahip)."""
from app.core.tenancy import set_tenant
from app.models.tables import WidgetConfig


def test_get_creates_disabled_config_with_snippet(as_role):
    r = as_role("OWNER").get("/api/v1/widget")
    d = r.json()["data"]
    assert r.status_code == 200 and d["enabled"] is False and d["public_key"].startswith("wk_")
    assert d["public_key"] in d["snippet"] and "/static/widget.js" in d["snippet"]


def test_put_updates(as_role):
    c = as_role("OWNER")
    r = c.put("/api/v1/widget", json={"enabled": True, "allowed_origins": ["https://ornek.com", "http://127.0.0.1:8030"],
                                      "placement": "inline", "color": "#112233", "language": "en"})
    d = r.json()["data"]
    assert r.status_code == 200 and d["enabled"] and d["placement"] == "inline" and len(d["allowed_origins"]) == 2


def test_put_validates(as_role):
    c = as_role("OWNER")
    base = {"enabled": True, "allowed_origins": [], "placement": "launcher", "color": "#112233", "language": "tr"}
    for bad in [{"allowed_origins": ["javascript:alert(1)"]}, {"allowed_origins": ["http://ornek.com"]},
                {"allowed_origins": ["https://ornek.com/"]}, {"allowed_origins": ["https://a.com; script-src *"]},
                {"allowed_origins": [f"https://a{i}.com" for i in range(11)]},
                {"color": "red"}, {"language": "de"}, {"placement": "popup"}]:
        assert c.put("/api/v1/widget", json={**base, **bad}).status_code == 422, bad


def test_rotate_changes_key(as_role):
    c = as_role("OWNER")
    old = c.get("/api/v1/widget").json()["data"]["public_key"]
    new = c.post("/api/v1/widget/rotate-key").json()["data"]["public_key"]
    assert new != old and new.startswith("wk_")


def test_config_is_per_tenant(tenant2, as_role, db):  # tenant2 önce (kilit)
    key1 = as_role("OWNER").get("/api/v1/widget").json()["data"]["public_key"]
    set_tenant(db, tenant2)
    from app.services import widget
    key2 = widget.get_config(db).public_key
    assert key1 != key2
    assert {c.tenant_id for c in db.query(WidgetConfig).filter(WidgetConfig.public_key.in_([key1, key2]))} == {1, 2}
