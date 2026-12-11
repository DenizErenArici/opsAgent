"""Faz C skills: ajan sadece ad + açıklamayı görür, tam metni load_skill ile yükler."""
import pytest

from app.agent import skills
from app.agent.prompts import DEFAULT_SYSTEM
from app.agent.tools import build_tools

IADE = """---
name: iade-inceleme
description: İade talebi gelince adım adım inceleme
---
1. get_ticket ile talebi oku.
2. search_docs ile iade politikasını bul.
"""


@pytest.fixture
def skill_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("SKILLS_DIR", str(tmp_path))
    (tmp_path / "iade-inceleme.md").write_text(IADE, encoding="utf-8")
    return tmp_path


def test_catalog_has_name_and_description_only(skill_dir):
    found = skills.load_all()
    assert list(found) == ["iade-inceleme"]
    assert found["iade-inceleme"].description == "İade talebi gelince adım adım inceleme"
    assert found["iade-inceleme"].body.startswith("1. get_ticket")


def test_invalid_files_are_skipped(skill_dir):
    (skill_dir / "Bozuk Ad.md").write_text(IADE, encoding="utf-8")  # dosya adı kurala uymuyor
    (skill_dir / "baslik-yok.md").write_text("sadece metin", encoding="utf-8")
    (skill_dir / "ad-uyusmuyor.md").write_text(IADE, encoding="utf-8")  # name != dosya adı
    assert list(skills.load_all()) == ["iade-inceleme"]


def test_missing_dir_means_no_skills(tmp_path, monkeypatch):
    monkeypatch.setenv("SKILLS_DIR", str(tmp_path / "yok"))
    assert skills.load_all() == {}


def test_tool_description_lists_catalog_not_body(db, skill_dir):
    tool = build_tools(db)["load_skill"]
    assert "iade-inceleme" in tool["description"] and "adım adım inceleme" in tool["description"]
    assert "get_ticket ile talebi oku" not in tool["description"]  # aşamalı yükleme


def test_load_skill_returns_body(db, skill_dir):
    out = build_tools(db)["load_skill"]["fn"](name="iade-inceleme")
    assert out["procedure"].startswith("1. get_ticket") and out["name"] == "iade-inceleme"


def test_unknown_or_path_like_name_is_rejected(db, skill_dir):
    fn = build_tools(db)["load_skill"]["fn"]
    assert "iade-inceleme" in fn(name="olmayan")["error"]  # mevcutları söyler
    assert "error" in fn(name="../../.env")


def test_no_skills_no_tool(db, tmp_path, monkeypatch):
    monkeypatch.setenv("SKILLS_DIR", str(tmp_path))
    assert "load_skill" not in build_tools(db)


def test_scenario_model_loads_skill_end_to_end(db, skill_dir):
    from app.agent.adapters.scenario import ScenarioModel
    from app.agent.loop import run_agent
    answer, log = run_agent("prosedür: iade-inceleme", ScenarioModel(), build_tools(db))
    assert log[0]["name"] == "load_skill"
    assert "1. get_ticket" in answer


def test_system_prompt_trusts_only_load_skill():
    assert "load_skill" in DEFAULT_SYSTEM
