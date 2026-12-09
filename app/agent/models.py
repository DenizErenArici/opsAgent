"""Hangi model kullanılacak: .env'deki AGENT_MODEL. Geçiş tek satır.

Tek model: mock | gemini | ollama. Virgüllü sıra yedeklemedir: "gemini,ollama" önce Gemini'yi
dener, hata verirse Ollama'ya düşer (FallbackModel).
"""
import os


def _one(choice: str):
    if choice == "gemini":
        from app.agent.adapters.gemini import GeminiModel  # anahtar yoksa burada hata verir

        return GeminiModel()
    if choice == "ollama":
        from app.agent.adapters.ollama import OllamaModel

        return OllamaModel()
    if choice == "mock":
        from app.agent.adapters.scenario import ScenarioModel

        return ScenarioModel()
    raise ValueError(f"bilinmeyen AGENT_MODEL: {choice!r} (mock | gemini | ollama)")


def get_model():
    """Worker her iş için yeni model kurar: yedeğe düşme durumu run'lar arasında taşınmaz."""
    choices = [c.strip() for c in os.environ.get("AGENT_MODEL", "mock").split(",") if c.strip()]
    if len(choices) == 1:
        return _one(choices[0])
    from app.agent.adapters.fallback import FallbackModel

    return FallbackModel([_one(c) for c in choices])
