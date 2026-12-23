"""Panelin yaptığı her işin JSON karşılığı (Aşama 3 hazırlığı: React panel sadece /api/v1'i kullanacak)."""
from app.models.enums import MessageKind, Role, TicketStatus
from app.services import tickets as tickets_service


def _draft(db, body="Merhaba, dekontu iletir misiniz?"):
    t = tickets_service.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]
    m = tickets_service.add_message(db, t.id, kind=MessageKind.DRAFT, author="OpsAgent", body=body)
    db.flush()
    return t.id, m.id


def test_me_returns_identity_and_role(as_role):
    data = as_role(Role.APPROVER).get("/api/v1/me").json()["data"]
    assert data["display"] == "onay@example.com" and data["role"] == "APPROVER"
    assert data["tenant_name"] == "Defterix" and data["user_id"] is not None


def test_runs_list_and_mine_filter(client, drain):
    rid = client.post("/api/v1/agent/runs", json={"question": "Açık talepleri listele"}).json()["data"]["id"]
    drain()
    runs = client.get("/api/v1/agent/runs").json()["data"]
    assert runs[0]["id"] == rid and runs[0]["started_by"] == "sahip@example.com"
    assert runs[0]["status"] == "DONE" and runs[0]["decisions"] == []
    assert [r["id"] for r in client.get("/api/v1/agent/runs?mine=true").json()["data"]] == [rid]


def test_draft_edit_versions_and_approve(as_role, db):
    tid, mid = _draft(db)
    agent = as_role(Role.AGENT)
    r = agent.post(f"/api/v1/tickets/{tid}/drafts/{mid}/edit", json={"body": "Merhaba, dekont lütfen."})
    assert r.status_code == 200 and r.json()["data"]["body"] == "Merhaba, dekont lütfen."
    versions = agent.get(f"/api/v1/tickets/{tid}/drafts/{mid}/versions").json()["data"]
    assert [v["action"] for v in versions] == ["message.added", "draft.edited"]
    assert versions[1]["actor"] == "temsilci@example.com" and versions[1]["after"]["body"] == "Merhaba, dekont lütfen."
    assert agent.post(f"/api/v1/tickets/{tid}/drafts/{mid}/approve", json={}).status_code == 403
    ok = as_role(Role.APPROVER).post(f"/api/v1/tickets/{tid}/drafts/{mid}/approve", json={})
    assert ok.status_code == 200 and ok.json()["data"]["kind"] == "REPLY"
    assert ok.json()["data"]["author"] == "onay@example.com"


def test_draft_edit_rejects_empty_and_stale_approve(as_role, db):
    # Hata dönen istek test oturumunu geri alır (taslak da gider): her test tek hatalı istekle biter.
    tid, mid = _draft(db)
    r = as_role(Role.APPROVER).post(f"/api/v1/tickets/{tid}/drafts/{mid}/approve", json={"shown_md5": "eski"})
    assert r.status_code == 409 and r.json()["success"] is False
    assert as_role(Role.AGENT).post(f"/api/v1/tickets/{tid}/drafts/{mid}/edit", json={"body": "  "}).status_code == 422


def test_audit_list_is_owner_only(as_role, db):
    _draft(db)
    events = as_role(Role.OWNER).get("/api/v1/audit?target_type=message&limit=5").json()["data"]
    assert events and all(e["target_type"] == "message" for e in events)
    assert as_role(Role.APPROVER).get("/api/v1/audit").status_code == 403


def test_versions_of_message_from_another_ticket_is_404(client, db):
    tid, mid = _draft(db)
    other = tickets_service.search_tickets(db, limit=2)[-1].id
    assert other != tid
    assert client.get(f"/api/v1/tickets/{other}/drafts/{mid}/versions").status_code == 404


def test_message_carries_md5_for_approve(as_role, db):
    tid, mid = _draft(db)
    msg = next(m for m in as_role(Role.APPROVER).get(f"/api/v1/tickets/{tid}").json()["data"]["messages"] if m["id"] == mid)
    ok = as_role(Role.APPROVER).post(f"/api/v1/tickets/{tid}/drafts/{mid}/approve", json={"shown_md5": msg["body_md5"]})
    assert ok.status_code == 200
