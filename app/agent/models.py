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


def get_supervisor():
    """Taslak denetleyicisi (Aşama 4): .env SUPERVISOR_MODEL = off | mock | gemini | ollama (virgüllü yedek).
    Boşsa ajanla aynı model; ajan mock ise denetleyici de mock (her taslağı geçirir)."""
    from app.agent.supervisor import ApproveAll

    choice = os.environ.get("SUPERVISOR_MODEL", "").strip()
    if choice == "off":
        return None
    if not choice:
        choice = os.environ.get("AGENT_MODEL", "mock").strip() or "mock"
    if choice == "mock":
        return ApproveAll()
    choices = [c.strip() for c in choice.split(",") if c.strip()]
    if len(choices) == 1:
        return _one(choices[0])
    from app.agent.adapters.fallback import FallbackModel

    return FallbackModel([_one(c) for c in choices])
