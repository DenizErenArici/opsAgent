"""Kiracının widget ayarı (Aşama 5b, spec §6.2). widget_configs platform tablosu (RLS yok):
panel tarafı her sorguda oturumun kiracısına açıkça filtreler; herkese açık taraf anahtarla bulur."""
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import config
from app.core.tenancy import current_tenant
from app.models.tables import WidgetConfig
from app.services import audit

FIELDS = ("enabled", "allowed_origins", "placement", "color", "language")


def _new_key() -> str:
    return "wk_" + secrets.token_urlsafe(16)


def get_config(s: Session) -> WidgetConfig:
    """Oturumun kiracısının ayarı; yoksa kapalı olarak açılır (anahtar hazır, form çalışmaz)."""
    tenant = current_tenant(s)
    cfg = s.scalar(select(WidgetConfig).where(WidgetConfig.tenant_id == tenant))
    if cfg is None:
        cfg = WidgetConfig(tenant_id=tenant, public_key=_new_key(), enabled=False, allowed_origins=[],
                           placement="launcher", color="#2f5d50", language="tr")
        s.add(cfg)
        s.flush()
    return cfg


def update_config(s: Session, **changes) -> WidgetConfig:
    cfg = get_config(s)
    before = {f: getattr(cfg, f) for f in FIELDS}
    for name, value in changes.items():
        if name not in FIELDS:
            raise ValueError(name)
        setattr(cfg, name, value)
    s.flush()
    audit.record(s, audit.WIDGET_UPDATED, "widget", cfg.id, before, {f: getattr(cfg, f) for f in FIELDS})
    return cfg


def rotate_key(s: Session) -> WidgetConfig:
    """Eski anahtar hemen çalışmaz (kiracı sitesindeki script satırı güncellenmeli). Takip bağlantıları
    kiracı kısa adını kullandığı için etkilenmez."""
    cfg = get_config(s)
    cfg.public_key = _new_key()
    s.flush()
    audit.record(s, audit.WIDGET_UPDATED, "widget", cfg.id, after={"public_key": "rotated"})
    return cfg


def public_config(s: Session, public_key: str) -> WidgetConfig | None:
    """Herkese açık istek için: sadece açık widget."""
    return s.scalar(select(WidgetConfig).where(WidgetConfig.public_key == public_key,
                                               WidgetConfig.enabled.is_(True)))


def snippet(cfg: WidgetConfig) -> str:
    return (f'<script src="{config.BASE_URL}/static/widget.js" data-key="{cfg.public_key}" '
            f'data-placement="{cfg.placement}" data-color="{cfg.color}" data-origin="{config.BASE_URL}" defer></script>')
