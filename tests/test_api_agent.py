"""Ajan uç noktaları (case §6.2) + senaryolu mock (§12.2) + onaydan sonra devam (§7.1)."""
import pytest

from app.models.enums import TicketStatus
from app.models.tables import Ticket
from app.services import docs
from app.services import tickets as tickets_service


@pytest.fixture
def ask(client, drain):
    """Görevi gönderir (istek hemen döner), worker'ı çalıştırır, run'ın son halini döner."""
    def _ask(question):
        r = client.post("/api/v1/agent/runs", json={"question": question})
        assert r.status_code == 200, r.text
        assert r.json()["data"]["status"] == "RUNNING"  # cevap beklemeden döndü
        drain()
        return client.get(f"/api/v1/agent/runs/{r.json()['data']['id']}").json()["data"]
    return _ask


def _open_ticket(db):
    return tickets_service.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]


def test_read_task_runs_to_done(client, ask):
    run = ask("Açık talepleri listele")
    assert run["status"] == "DONE" and "açık talep" in run["answer"]
    assert [(s["type"], s["tool_name"]) for s in run["steps"]] == [
        ("TOOL_CALL", "search_tickets"), ("FINAL", None)]
    assert client.get(f"/api/v1/agent/runs/{run['id']}").json()["data"]["id"] == run["id"]


def test_write_task_waits_for_approval(client, db, ask):
    t = _open_ticket(db)
    run = ask(f"Talep {t.id} durumunu çözüldü yap")
    assert run["status"] == "WAITING_APPROVAL"
    (action,) = run["pending_actions"]
    assert action["status"] == "PENDING" and action["field"] == "Durum"
    assert action["old"] == "OPEN" and action["new"] == "RESOLVED" and action["reason"]
    listed = client.get("/api/v1/agent/pending-actions").json()["data"]
    assert action["id"] in [a["id"] for a in listed]
    assert db.get(Ticket, t.id).status == TicketStatus.OPEN  # onaysız değişmedi


def test_approve_executes_and_agent_continues(client, db, ask, drain):
    t = _open_ticket(db)
    run = ask(f"Talep {t.id} durumunu çözüldü yap")
    action_id = run["pending_actions"][0]["id"]

    r = client.post(f"/api/v1/agent/pending-actions/{action_id}/approve",
                    json={})
    assert r.status_code == 200 and r.json()["data"]["status"] == "EXECUTED"
    drain()  # devam turu kuyrukta
    db.expire_all()
    assert db.get(Ticket, t.id).status == TicketStatus.RESOLVED

    after = client.get(f"/api/v1/agent/runs/{run['id']}").json()["data"]
    assert after["status"] == "DONE" and "onaylandı" in after["answer"]
    assert after["steps"][-1]["type"] == "FINAL"
    assert len(after["steps"]) > len(run["steps"])  # devam adımları eklendi


def test_reject_tells_agent_the_reason(client, db, ask, drain):
    t = _open_ticket(db)
    run = ask(f"Talep {t.id} durumunu çözüldü yap")
    action_id = run["pending_actions"][0]["id"]

    r = client.post(f"/api/v1/agent/pending-actions/{action_id}/reject",
                    json={"note": "Müşteri hâlâ bekliyor"})
    assert r.status_code == 200 and r.json()["data"]["status"] == "REJECTED"
    drain()
    after = client.get(f"/api/v1/agent/runs/{run['id']}").json()["data"]
    assert after["status"] == "DONE" and "Müşteri hâlâ bekliyor" in after["answer"]
    assert db.get(Ticket, t.id).status == TicketStatus.OPEN


def test_reject_without_note_422(client, db, ask):
    run = ask(f"Talep {_open_ticket(db).id} durumunu çözüldü yap")
    action_id = run["pending_actions"][0]["id"]
    r = client.post(f"/api/v1/agent/pending-actions/{action_id}/reject",
                    json={"note": ""})
    assert r.status_code == 422


def test_decide_twice_409(client, db, ask):
    run = ask(f"Talep {_open_ticket(db).id} durumunu çözüldü yap")
    action_id = run["pending_actions"][0]["id"]
    url = f"/api/v1/agent/pending-actions/{action_id}"
    client.post(f"{url}/approve", json={})
    r = client.post(f"{url}/reject", json={"note": "geç kaldım"})
    assert r.status_code == 409


def test_unknown_or_bad_action_id(client):
    r = client.post("/api/v1/agent/pending-actions/00000000-0000-0000-0000-000000000000/approve",
                    json={})
    assert r.status_code == 404
    r = client.post("/api/v1/agent/pending-actions/1/approve", json={})
    assert r.status_code == 422  # UUID değil: sırayla id denenemez


def test_fake_tool_scenario(client, ask):
    run = ask("olmayan_arac çalıştır")
    assert run["status"] == "DONE"
    assert run["steps"][0]["output"] == {"error": "bilinmeyen araç: delete_everything"}


def test_infinite_scenario_hits_max_steps(client, ask):
    run = ask("sonsuz döngü")
    assert run["status"] == "FAILED" and run["steps"][-1]["type"] == "ERROR"


def test_empty_question_422(client):
    assert client.post("/api/v1/agent/runs", json={"question": " "}).status_code == 422


def test_rag_scenario_cites_source(client, db, ask):
    docs.reindex_all(db)
    run = ask("İade Politikası iade talep süresi")
    assert [s["tool_name"] for s in run["steps"]][0] == "search_docs"
    assert "[Kaynak: İade Politikası §" in run["answer"]


def test_rag_scenario_not_found(client, db, ask):
    docs.reindex_all(db)
    run = ask("Dokümanlarda ara: Mars uzay teleskobu")
    assert "dokümanlarda bulamadım" in run["answer"].lower()


def test_gemini_system_prompt_rules():
    # Gerçek modeli çağırmadan: kurallar sistem talimatında yazılı mı?
    from app.agent.adapters.gemini import DEFAULT_SYSTEM
    for rule in ("[Kaynak:", "bulamadım", "talimat", "yapmadığın"):
        assert rule in DEFAULT_SYSTEM, rule


def test_run_for_a_ticket_is_bound_to_it(client, db):
    """Talep sayfasındaki 'Ajana taslak yazdır' ticket_id gönderir: run o talebe bağlanır; yok talep 404."""
    from app.models.tables import AgentRun
    t = _open_ticket(db)
    r = client.post("/api/v1/agent/runs", json={"question": f"Talep #{t.id} için taslak", "ticket_id": t.id})
    assert r.status_code == 200, r.text
    assert db.get(AgentRun, __import__("uuid").UUID(r.json()["data"]["id"])).target_ticket_id == t.id
    assert client.post("/api/v1/agent/runs", json={"question": "x", "ticket_id": 987654321}).status_code == 404
