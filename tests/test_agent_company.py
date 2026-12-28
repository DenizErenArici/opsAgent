"""Ajanın şirket bilgisi kiracıdan gelir (Aşama 1a): sistem talimatı şirket adı ve tarih içermez."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.agent.adapters.base import ModelReply
from app.agent.adapters.scenario import ScenarioModel
from app.agent.prompts import DEFAULT_SYSTEM
from app.core.config import TODAY
from app.core.tenancy import set_tenant
from app.models.enums import TenantKind
from app.models.tables import Tenant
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


def test_system_prompt_has_no_date():
    # Tarih kiracıya göre değişir: şirket satırında, sistem talimatında değil.
    assert "Bugünün tarihi" not in DEFAULT_SYSTEM and TODAY.isoformat() not in DEFAULT_SYSTEM


def test_signup_tenant_lives_today():
    real = datetime.now(ZoneInfo("Europe/Istanbul")).date()
    assert agent_runs.today_for(Tenant(kind=TenantKind.SIGNUP)) == real


@pytest.mark.parametrize("kind", [TenantKind.SEED, TenantKind.DEMO, TenantKind.TEMPLATE])
def test_seeded_tenants_keep_simulation_date(kind):
    # Seed/demo verisi TODAY'e göre üretildi; gerçek tarih verilirse talepler haftalarca eski görünür.
    assert agent_runs.today_for(Tenant(kind=kind)) == TODAY


def test_prompt_starts_with_tenant_company(db):
    set_tenant(db, 2)
    rec = Recorder()
    agent_runs.start_run(db, "randevu iptali nasıl yapılır?", rec)
    first = rec.tasks[0]
    assert first.startswith("Şirket: Rezervix (kuaför, klinik ve stüdyolar için online randevu yazılımı). "
                           f"Bugünün tarihi: {TODAY.isoformat()}.\n")
    assert "Defterix" not in first


def test_company_line_defterix(db):
    assert agent_runs.company_line(db) == ("Şirket: Defterix (küçük işletmeler için bulut ön muhasebe). "
                                           f"Bugünün tarihi: {TODAY.isoformat()}.")


def test_scenario_ignores_company_line(db):
    # Senaryolu mock görev metninden arama sorgusu ve talep numarası okur; şirket satırı karışmamalı.
    run = agent_runs.start_run(db, "iade süresi kaç gün", ScenarioModel(latency_ms=0))
    call = next(st for st in run.steps if st.tool_name == "search_docs")
    assert call.input == {"query": "iade süresi kaç gün"}
