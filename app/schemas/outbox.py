from datetime import datetime

from pydantic import BaseModel, ConfigDict


class OutboxItem(BaseModel):
    """Demo giden kutusu satırı (gönderilmemiş e-posta ya da webhook çağrısı). Gövde düz metin."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    recipient: str
    subject: str
    body: str
    created_at: datetime
