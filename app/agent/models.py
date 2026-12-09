"""Hangi model kullanılacak: .env'deki AGENT_MODEL (mock | gemini | ollama). Geçiş tek satır."""
import os


def get_model():
    choice = os.environ.get("AGENT_MODEL", "mock")
    if choice == "gemini":
        from app.agent.adapters.gemini import GeminiModel  # anahtar yoksa burada hata verir

        return GeminiModel()
    if choice == "ollama":
        from app.agent.adapters.ollama import OllamaModel

        return OllamaModel()
    from app.agent.adapters.scenario import ScenarioModel

    return ScenarioModel()
