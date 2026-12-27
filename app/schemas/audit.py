from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    at: datetime
    actor: str
    action: str
    target_type: str
    target_id: str
    before: dict | None
    after: dict | None


class MeOut(BaseModel):
    """Oturumdaki kimlik: React panel menüyü ve düğmeleri role göre çizer."""
    display: str
    role: str
    user_id: int | None
    tenant_id: int
    tenant_name: str
    tenant_kind: str  # SEED | SIGNUP | DEMO | TEMPLATE
    demo_urls: list[str] = []  # demoda MCP/tarayıcının gidebileceği örnek sunucular (config.DEMO_EGRESS_ALLOW)
    # Çerezli oturumda yazma isteklerinin X-CSRF-Token değeri; API anahtarında yok. Aynı kökenden
    # okunur (CORS yok): başka site bu cevabı okuyamaz.
    csrf_token: str | None
