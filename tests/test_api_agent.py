"""Ajan uç noktaları (case §6.2) + senaryolu mock (§12.2) + onaydan sonra devam (§7.1)."""
from app.models.enums import TicketStatus
from app.models.tables import Ticket
from app.services import docs
from app.services import tickets as tickets_service


def _ask(client, question):
    r = client.post("/api/v1/agent/runs", json={"question": question})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _open_ticket(db):
    return tickets_service.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]


def test_read_task_runs_to_done(client):
    run = _ask(client, "Açık talepleri listele")
    assert run["status"] == "DONE" and "açık talep" in run["answer"]
    assert [(s["type"], s["tool_name"]) for s in run["steps"]] == [
        ("TOOL_CALL", "search_tickets"), ("FINAL", None)]
    assert client.get(f"/api/v1/agent/runs/{run['id']}").json()["data"]["id"] == run["id"]


def test_write_task_waits_for_approval(client, db):
    t = _open_ticket(db)
    run = _ask(client, f"Talep {t.id} durumunu çözüldü yap")
    assert run["status"] == "WAITING_APPROVAL"
    (action,) = run["pending_actions"]
    assert action["status"] == "PENDING" and action["field"] == "Durum"
    assert action["old"] == "OPEN" and action["new"] == "RESOLVED" and action["reason"]
    listed = client.get("/api/v1/agent/pending-actions").json()["data"]
    assert action["id"] in [a["id"] for a in listed]
    assert db.get(Ticket, t.id).status == TicketStatus.OPEN  # onaysız değişmedi


def test_approve_executes_and_agent_continues(client, db):
    t = _open_ticket(db)
    run = _ask(client, f"Talep {t.id} durumunu çözüldü yap")
    action_id = run["pending_actions"][0]["id"]

    r = client.post(f"/api/v1/agent/pending-actions/{action_id}/approve",
                    json={"decided_by": "Deniz"})
    assert r.status_code == 200 and r.json()["data"]["status"] == "EXECUTED"
    db.expire_all()
    assert db.get(Ticket, t.id).status == TicketStatus.RESOLVED

    after = client.get(f"/api/v1/agent/runs/{run['id']}").json()["data"]
    assert after["status"] == "DONE" and "onaylandı" in after["answer"]
    assert after["steps"][-1]["type"] == "FINAL"
    assert len(after["steps"]) > len(run["steps"])  # devam adımları eklendi


def test_reject_tells_agent_the_reason(client, db):
    t = _open_ticket(db)
    run = _ask(client, f"Talep {t.id} durumunu çözüldü yap")
    action_id = run["pending_actions"][0]["id"]

    r = client.post(f"/api/v1/agent/pending-actions/{action_id}/reject",
                    json={"decided_by": "Deniz", "note": "Müşteri hâlâ bekliyor"})
    assert r.status_code == 200 and r.json()["data"]["status"] == "REJECTED"
    after = client.get(f"/api/v1/agent/runs/{run['id']}").json()["data"]
    assert after["status"] == "DONE" and "Müşteri hâlâ bekliyor" in after["answer"]
    assert db.get(Ticket, t.id).status == TicketStatus.OPEN


def test_reject_without_note_422(client, db):
    run = _ask(client, f"Talep {_open_ticket(db).id} durumunu çözüldü yap")
    action_id = run["pending_actions"][0]["id"]
    r = client.post(f"/api/v1/agent/pending-actions/{action_id}/reject",
                    json={"decided_by": "Deniz", "note": ""})
    assert r.status_code == 422


def test_decide_twice_409(client, db):
    run = _ask(client, f"Talep {_open_ticket(db).id} durumunu çözüldü yap")
    action_id = run["pending_actions"][0]["id"]
    url = f"/api/v1/agent/pending-actions/{action_id}"
    client.post(f"{url}/approve", json={"decided_by": "Deniz"})
    r = client.post(f"{url}/reject", json={"decided_by": "Deniz", "note": "geç kaldım"})
    assert r.status_code == 409


def test_unknown_or_bad_action_id(client):
    r = client.post("/api/v1/agent/pending-actions/00000000-0000-0000-0000-000000000000/approve",
                    json={"decided_by": "Deniz"})
    assert r.status_code == 404
    r = client.post("/api/v1/agent/pending-actions/1/approve", json={"decided_by": "Deniz"})
    assert r.status_code == 422  # UUID değil: sırayla id denenemez


def test_fake_tool_scenario(client):
    run = _ask(client, "olmayan_arac çalıştır")
    assert run["status"] == "DONE"
    assert run["steps"][0]["output"] == {"error": "bilinmeyen araç: delete_everything"}


def test_infinite_scenario_hits_max_steps(client):
    run = _ask(client, "sonsuz döngü")
    assert run["status"] == "FAILED" and run["steps"][-1]["type"] == "ERROR"


def test_empty_question_422(client):
    assert client.post("/api/v1/agent/runs", json={"question": " "}).status_code == 422


def test_rag_scenario_cites_source(client, db):
    docs.reindex_all(db)
    run = _ask(client, "İade Politikası iade talep süresi")
    assert [s["tool_name"] for s in run["steps"]][0] == "search_docs"
    assert "[Kaynak: İade Politikası §" in run["answer"]


def test_rag_scenario_not_found(client, db):
    docs.reindex_all(db)
    run = _ask(client, "Dokümanlarda ara: Mars uzay teleskobu")
    assert "dokümanlarda bulamadım" in run["answer"].lower()


def test_gemini_system_prompt_rules():
    # Gerçek modeli çağırmadan: kurallar sistem talimatında yazılı mı?
    from app.agent.adapters.gemini import DEFAULT_SYSTEM
    for rule in ("[Kaynak:", "bulamadım", "talimat", "yapmadığın"):
        assert rule in DEFAULT_SYSTEM, rule
