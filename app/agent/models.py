"""Hangi model kullanılacak: .env'deki AGENT_MODEL (mock | gemini). Geçiş tek satır."""
import os


def get_model():
    if os.environ.get("AGENT_MODEL", "mock") == "gemini":
        from app.agent.adapters.gemini import GeminiModel  # anahtar yoksa burada hata verir

        return GeminiModel()
    from app.agent.adapters.scenario import ScenarioModel

    return ScenarioModel()
