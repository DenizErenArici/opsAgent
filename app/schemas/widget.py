"""Widget ayarı şemaları (Aşama 5b)."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ORIGIN_RE = re.compile(r"^https?://[a-z0-9.-]+(:\d{1,5})?$")
LOCAL_HOSTS = ("127.0.0.1", "localhost")


class WidgetIn(BaseModel):
    enabled: bool
    allowed_origins: list[str] = Field(max_length=10)
    placement: Literal["launcher", "inline"]
    color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    language: Literal["tr", "en"]

    @field_validator("allowed_origins")
    @classmethod
    def _origins(cls, values: list[str]) -> list[str]:
        # Değer CSP başlığına (frame-ancestors) yazılır: biçim dar tutulur, ';' ya da boşluk giremez.
        out = []
        for v in values:
            v = v.strip().lower()
            if not ORIGIN_RE.match(v):
                raise ValueError(f"adres biçimi https://ornek.com olmalı (yol ve / yok): {v}")
            if v.startswith("http://") and v.split("//", 1)[1].split(":")[0] not in LOCAL_HOSTS:
                raise ValueError(f"http sadece 127.0.0.1 / localhost için (geliştirme): {v}")
            out.append(v)
        return list(dict.fromkeys(out))


class WidgetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    public_key: str
    enabled: bool
    allowed_origins: list[str]
    placement: str
    color: str
    language: str
    snippet: str = ""
