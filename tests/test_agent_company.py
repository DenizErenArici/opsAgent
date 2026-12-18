"""Ajanın şirket bilgisi kiracıdan gelir (Aşama 1a): sistem talimatı şirket adı içermez."""
from app.agent.adapters.base import ModelReply
from app.agent.adapters.scenario import ScenarioModel
from app.agent.prompts import DEFAULT_SYSTEM
from app.core.tenancy import set_tenant
from app.services import agent_runs


class Recorder:
    model = "recorder"

    def __init__(self):
        self.tasks = []

    def generate(self, messages, tools):
        self.tasks.append(messages[0]["content"])
        return ModelReply(text="tamam")


def test_system_prompt_names_no_company():
    assert "Defterix" not in DEFAULT_SYSTEM and "Rezervix" not in DEFAULT_SYSTEM


def test_prompt_starts_with_tenant_company(db):
    set_tenant(db, 2)
    rec = Recorder()
    agent_runs.start_run(db, "randevu iptali nasıl yapılır?", rec)
    first = rec.tasks[0]
    assert first.startswith("Şirket: Rezervix (kuaför, klinik ve stüdyolar için online randevu yazılımı).\n")
    assert "Defterix" not in first


def test_company_line_defterix(db):
    assert agent_runs.company_line(db) == "Şirket: Defterix (küçük işletmeler için bulut ön muhasebe)."


def test_scenario_ignores_company_line(db):
    # Senaryolu mock görev metninden arama sorgusu ve talep numarası okur; şirket satırı karışmamalı.
    run = agent_runs.start_run(db, "iade süresi kaç gün", ScenarioModel(latency_ms=0))
    call = next(st for st in run.steps if st.tool_name == "search_docs")
    assert call.input == {"query": "iade süresi kaç gün"}
