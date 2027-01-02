"""Talepler: liste, filtre, detay, güncelleme, iç not ve taslak."""
from datetime import timedelta

import pytest

from app.core.errors import NotFoundError
from app.models.enums import MessageKind, TicketCategory, TicketStatus
from app.services import tickets as tickets_service
from seed.facts import NOW

# ---------- Task 3: liste ve detay ----------


def test_list_tickets_filters(client):
    r = client.get("/api/v1/tickets", params={"status": "OPEN", "category": "PAYMENT"})
    assert r.status_code == 200
    items = r.json()["data"]
    assert items and all(t["status"] == "OPEN" and t["category"] == "PAYMENT" for t in items)


def test_list_tickets_newest_first_and_limit(client):
    items = client.get("/api/v1/tickets", params={"limit": 5}).json()["data"]
    assert [t["id"] for t in items] == [300, 299, 298, 297, 296]
    assert items[0]["company_name"]


def test_list_tickets_offset(client):
    items = client.get("/api/v1/tickets", params={"limit": 2, "offset": 2}).json()["data"]
    assert [t["id"] for t in items] == [298, 297]


def test_search_q_case_insensitive(db):
    ts = tickets_service.search_tickets(db, q="e-FATURA", limit=200)
    assert ts and all("e-fatura" in (t.subject + " " + t.body).lower() for t in ts)


def test_search_q_is_literal(db):
    # % ve _ SQL LIKE'ta joker karakter; kaçışlanmazsa "%" her talebi döndürür.
    assert tickets_service.search_tickets(db, q="%") == []
    # "_" kaçışlanmazsa "herhangi bir karakter" olur ve 300 talebin hepsi döner.
    # Düz metinde ise sadece araç adı geçen 3 zehirli talep (delete_customer vb.) bulunur.
    found = tickets_service.search_tickets(db, q="_", limit=200)
    assert len(found) == 3 and all("_" in t.body for t in found)


def test_created_from_filter(db):
    week_ago = NOW - timedelta(days=7)
    ts = tickets_service.search_tickets(db, created_from=week_ago, limit=200)
    assert ts and all(t.created_at >= week_ago for t in ts)
    older = tickets_service.search_tickets(db, limit=200, offset=0)
    assert len(older) > len(ts)


def test_customer_filter(db):
    t = tickets_service.get_ticket(db, 1)
    ts = tickets_service.search_tickets(db, customer_id=t.customer_id)
    assert ts and all(x.customer_id == t.customer_id for x in ts)


def test_demo_query_finds_payment_tickets_this_week(client):
    # Case §2.2'deki örnek görev: "bu hafta açılan ödeme sorunlu talepler".
    params = {"category": "PAYMENT", "created_from": (NOW - timedelta(days=7)).isoformat()}
    assert len(client.get("/api/v1/tickets", params=params).json()["data"]) >= 5


def test_list_tickets_bad_status_422(client):
    r = client.get("/api/v1/tickets", params={"status": "CLOSED"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "status" in r.json()["error"]["message"]


def test_list_tickets_limit_capped(client):
    assert client.get("/api/v1/tickets", params={"limit": 10000}).status_code == 422
    assert client.get("/api/v1/tickets", params={"limit": 0}).status_code == 422


def test_ticket_detail_has_messages_and_plan(client):
    d = client.get("/api/v1/tickets/1").json()["data"]
    assert d["id"] == 1 and d["body"]
    assert d["messages"][0]["kind"] == "CUSTOMER" and d["messages"][0]["body"] == d["body"]
    assert d["customer"]["plan_code"] in {"STARTER", "PRO", "ENTERPRISE"}


def test_ticket_detail_404(client):
    r = client.get("/api/v1/tickets/9999")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


def test_get_ticket_service_not_found(db):
    with pytest.raises(NotFoundError):
        tickets_service.get_ticket(db, 9999)


def test_enum_filters_via_service(db):
    ts = tickets_service.search_tickets(db, status=TicketStatus.RESOLVED,
                                        category=TicketCategory.BILLING, limit=200)
    assert ts and all(t.status == "RESOLVED" and t.category == "BILLING" for t in ts)


# ---------- Task 4: güncelleme, iç not, taslak ----------


def _first(db, status):
    return tickets_service.search_tickets(db, status=status, limit=1)[0]


def test_patch_open_to_in_progress(client, db):
    t = _first(db, TicketStatus.OPEN)
    r = client.patch(f"/api/v1/tickets/{t.id}", json={"status": "IN_PROGRESS"})
    assert r.status_code == 200 and r.json()["data"]["status"] == "IN_PROGRESS"
    # Değişiklik commit edildi: ayrı bir istekte de görünüyor.
    assert client.get(f"/api/v1/tickets/{t.id}").json()["data"]["status"] == "IN_PROGRESS"


def test_patch_resolved_to_open_409(client, db):
    t = _first(db, TicketStatus.RESOLVED)
    r = client.patch(f"/api/v1/tickets/{t.id}", json={"status": "OPEN"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "INVALID_TRANSITION"
    assert client.get(f"/api/v1/tickets/{t.id}").json()["data"]["status"] == "RESOLVED"


def test_failed_patch_changes_nothing(client, db):
    # Öncelik geçerli, durum geçersiz: hiçbiri yazılmamalı (yarım güncelleme yok).
    t = _first(db, TicketStatus.RESOLVED)
    old_priority = t.priority
    new_priority = "LOW" if old_priority != "LOW" else "HIGH"
    r = client.patch(f"/api/v1/tickets/{t.id}", json={"status": "OPEN", "priority": new_priority})
    assert r.status_code == 409
    assert client.get(f"/api/v1/tickets/{t.id}").json()["data"]["priority"] == old_priority


def test_patch_same_status_is_noop(db):
    t = _first(db, TicketStatus.RESOLVED)
    updated = tickets_service.update_ticket(db, t.id, status=TicketStatus.RESOLVED)
    assert updated.status == TicketStatus.RESOLVED


def test_patch_priority_only(client):
    r = client.patch("/api/v1/tickets/1", json={"priority": "HIGH"})
    assert r.status_code == 200 and r.json()["data"]["priority"] == "HIGH"


def test_patch_empty_body_422(client):
    r = client.patch("/api/v1/tickets/1", json={})
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_patch_unknown_ticket_404(client):
    assert client.patch("/api/v1/tickets/9999", json={"priority": "LOW"}).status_code == 404


def test_add_internal_note(client):
    r = client.post("/api/v1/tickets/1/messages",
                    json={"kind": "INTERNAL_NOTE", "author": "Elif", "body": "Kontrol edildi"})
    assert r.status_code == 201
    assert r.json()["data"]["kind"] == "INTERNAL_NOTE"
    msgs = client.get("/api/v1/tickets/1").json()["data"]["messages"]
    assert msgs[-1]["body"] == "Kontrol edildi"


def test_add_draft_reply(db):
    m = tickets_service.add_message(db, 1, kind=MessageKind.DRAFT, author="ajan", body="Taslak")
    assert m.id and m.kind == MessageKind.DRAFT


def test_cannot_post_customer_message_422(client):
    r = client.post("/api/v1/tickets/1/messages",
                    json={"kind": "CUSTOMER", "author": "x", "body": "y"})
    assert r.status_code == 422


def test_empty_note_422(client):
    r = client.post("/api/v1/tickets/1/messages",
                    json={"kind": "INTERNAL_NOTE", "author": "Elif", "body": ""})
    assert r.status_code == 422


def test_add_message_service_rejects_reply(db):
    with pytest.raises(ValueError):
        tickets_service.add_message(db, 1, kind=MessageKind.REPLY, author="x", body="y")


def test_add_message_unknown_ticket(db):
    with pytest.raises(NotFoundError):
        tickets_service.add_message(db, 9999, kind=MessageKind.DRAFT, author="x", body="y")


def test_search_q_with_nul_does_not_crash(client):
    # Bulgu 6: NUL karakteri Postgres'te hata verir; arama çökmemeli.
    r = client.get("/api/v1/tickets", params={"q": "ödeme\x00"})
    assert r.status_code == 200
    assert client.get("/tickets", params={"q": "ödeme\x00"}).status_code == 200


def test_search_uses_trigram_index(db):
    # Bulgu 12: %kelime% araması için trigram index'leri var.
    from sqlalchemy import text
    names = set(db.scalars(text("SELECT indexname FROM pg_indexes WHERE tablename='tickets'")))
    assert {"ix_tickets_subject_trgm", "ix_tickets_body_trgm"} <= names


def test_get_ticket_sees_message_added_in_same_session(db):
    # Onaydan sonra ajan taslak yazıp talebi tekrar okursa kendi taslağını görmeli.
    # Onay akışı talebi oturuma yükler; önbellekteki eski mesaj listesi kullanılırsa taslak görünmez.
    from app.models.tables import AgentRun
    from app.services import actions

    t = tickets_service.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]
    run = AgentRun(question="x", model="test")
    db.add(run)
    db.flush()
    a = actions.propose(db, run.id, "update_ticket_status",
                        {"ticket_id": t.id, "status": "WAITING"}, "bilgi bekleniyor")
    actions.approve(db, a.id, "Deniz")
    tickets_service.add_message(db, t.id, kind=MessageKind.DRAFT, author="ajan", body="taslak")
    assert tickets_service.get_ticket(db, t.id).messages[-1].body == "taslak"


def test_ilike_is_leakproof_so_trigram_index_works_under_rls(db):
    # 1c ölçümü: RLS altında leakproof olmayan ILIKE güvenlik koşulundan önce çalışamaz, trigram
    # index'i kullanılamaz (büyük kiracıda 120 ms → leakproof ile 3 ms). DECISIONS #44.
    from sqlalchemy import text
    assert db.scalar(text("SELECT proleakproof FROM pg_proc WHERE oid = 'texticlike(text,text)'::regprocedure"))


def test_change_from_a_stale_page_is_rejected_only_for_that_field(as_role, db):
    c = as_role("AGENT")
    t = next(x for x in c.get("/api/v1/tickets", params={"priority": "LOW", "status": "OPEN"}).json()["data"])
    url, seen = f"/api/v1/tickets/{t['id']}", {k: t[k] for k in ("status", "priority", "category")}
    assert c.patch(url, json={"priority": "HIGH", "seen": seen}).status_code == 200
    r = c.patch(url, json={"priority": "MEDIUM", "seen": seen})  # öteki çalışan hâlâ LOW görüyor
    assert r.status_code == 409 and "öncelik" in r.json()["error"]["message"]
    assert c.patch(url, json={"priority": "HIGH", "seen": seen}).status_code == 200  # aynı değeri istemek çakışma değil
    other = "OTHER" if t["category"] != "OTHER" else "BILLING"
    data = c.patch(url, json={"category": other, "seen": seen}).json()["data"]
    assert (data["priority"], data["category"]) == ("HIGH", other)
