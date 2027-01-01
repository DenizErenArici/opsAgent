"""Kiracının dış MCP sunucuları (DECISIONS #55): kayıt, türetilmiş token, araç önbelleği, ajana açılan araçlar.

Token DB'de durmaz: SECRET_KEY + kiracı + sunucu + sürümden türetilir (webhooks.secret_for deseni); sadece
oluşturma ve çevirmede bir kez döner. Ağ sadece refresh_tools'ta (araç listesi); ajan kurulumu önbellekten okur.
Servis commit etmez.
"""
import base64
import hashlib
import hmac
import re
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agent import mcp_client
from app.agent.mcp_client import Endpoint, McpUnavailable
from app.core import config
from app.core.egress import UnsafeUrl, check_url
from app.core.errors import AppError, ConflictError, InvalidInputError, NotFoundError
from app.models.enums import McpAuth
from app.models.tables import McpServer
from app.services import audit, demo

MAX_SERVERS = 3
MAX_TOOLS = 8  # kiracı genelinde açık dış araç: her araç her adımda modelin girdisine eklenir
NAME = re.compile(r"^[a-z][a-z0-9_]{1,19}$")
TOOL_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # model sağlayıcılarının fonksiyon adı kuralı
_TR = str.maketrans("çğıöşüÇĞİÖŞÜâîû", "cgiosuCGIOSUaiu")


def slug(label: str) -> str:
    """Görünen addan teknik ad: Türkçe harf sadeleşir, harf/rakam dışı '_' olur, harfle başlar, en çok 20.
    Boş kalırsa '' (çağıran reddeder)."""
    base = re.sub(r"[^a-z0-9]+", "_", label.translate(_TR).lower()).strip("_")
    if base and not base[0].isalpha():
        base = "m_" + base
    return base[:20].rstrip("_")


def token_for(tenant_id: int, server_id: int, version: int) -> str:
    if not config.SECRET_KEY:
        raise RuntimeError("SECRET_KEY yok: .env'e ekle.")
    raw = hmac.new(config.SECRET_KEY.encode(), f"mcp:{tenant_id}:{server_id}:{version}".encode(),
                   hashlib.sha256).digest()
    return "mcpt_" + base64.urlsafe_b64encode(raw).decode().rstrip("=")


def tool_name(server_name: str, tool: str) -> str | None:
    """Ajanın gördüğü ad; sağlayıcı kuralına uymazsa None (araç listelenir ama açılamaz)."""
    name = f"{server_name}__{tool}"
    return name if TOOL_NAME.fullmatch(name) else None


def endpoint(server: McpServer) -> Endpoint:
    token = token_for(server.tenant_id, server.id, server.token_version) if server.auth == McpAuth.TOKEN else None
    return Endpoint(server.url, token)


def _server(s: Session, server_id: int) -> McpServer:
    srv = s.get(McpServer, server_id)  # RLS: başka kiracının sunucusu "yok" görünür
    if srv is None:
        raise NotFoundError("MCP sunucusu bulunamadı")
    return srv


def _safe(url: str) -> str:
    try:
        check_url(url)
    except UnsafeUrl as e:
        raise AppError(str(e)) from None
    return url


def _state(srv: McpServer) -> dict:
    return {"name": srv.name, "label": srv.label, "url": srv.url, "auth": str(srv.auth), "active": srv.active,
            "token_version": srv.token_version, "enabled_tools": list(srv.enabled_tools)}


def list_servers(s: Session) -> list[McpServer]:
    return list(s.scalars(select(McpServer).order_by(McpServer.id)))


def _unique_name(s: Session, base: str) -> str:
    taken = set(s.scalars(select(McpServer.name)))
    name, n = base, 2
    while name in taken:  # en çok 3 sunucu: döngü kısa
        name, n = f"{base[:20 - len(str(n)) - 1]}_{n}", n + 1
    return name


def create_server(s: Session, label: str, url: str, auth: str) -> tuple[McpServer, str | None]:
    label = label.strip()
    base = slug(label)
    if not 2 <= len(label) <= 40 or len(base) < 2:
        raise InvalidInputError("Ad 2-40 karakter olmalı ve en az iki harf ya da rakam içermeli.")
    if s.scalar(select(func.count()).select_from(McpServer)) >= MAX_SERVERS:
        raise ConflictError(f"En fazla {MAX_SERVERS} MCP sunucusu bağlanabilir")
    if any(x.casefold() == label.casefold() for x in s.scalars(select(McpServer.label))):
        raise ConflictError(f"'{label}' adlı bir bağlantı zaten var")
    demo.check_egress(s, url)
    srv = McpServer(name=_unique_name(s, base), label=label, url=_safe(url), auth=McpAuth(auth), token_version=1,
                    tools=[], enabled_tools=[], active=True)
    try:
        with s.begin_nested():
            s.add(srv)
            s.flush()
    except IntegrityError:  # aynı anda iki ekleme aynı teknik adı aldıysa
        raise ConflictError(f"'{label}' adlı bir bağlantı zaten var") from None
    audit.record(s, audit.MCP_CREATED, "mcp_server", srv.id, None, _state(srv))
    return srv, endpoint(srv).token


def update_server(s: Session, server_id: int, *, url: str | None = None, active: bool | None = None,
                  label: str | None = None) -> McpServer:
    srv = _server(s, server_id)
    before = _state(srv)
    if label is not None and label.strip() != srv.label:
        # Sadece görünen ad değişir; teknik ad (name) sabit: eski izler ve açık araç adları bozulmasın.
        label = label.strip()
        if len(label) < 2:
            raise InvalidInputError("Ad 2-40 karakter olmalı.")
        if any(x.casefold() == label.casefold() for x in s.scalars(select(McpServer.label).where(McpServer.id != srv.id))):
            raise ConflictError(f"'{label}' adlı bir bağlantı zaten var")
        srv.label = label
    if url is not None and url != srv.url:
        # Onaylanan araçlar eski adresteki sunucu içindi: yeni sunucunun araçları getirilip yeniden onaylanmalı.
        demo.check_egress(s, url)
        srv.url = _safe(url)
        srv.tools, srv.enabled_tools, srv.last_checked_at, srv.last_error = [], [], None, None
    if active is not None:
        srv.active = active
    s.flush()
    audit.record(s, audit.MCP_UPDATED, "mcp_server", srv.id, before, _state(srv))
    return srv


def delete_server(s: Session, server_id: int) -> None:
    srv = _server(s, server_id)
    audit.record(s, audit.MCP_DELETED, "mcp_server", srv.id, _state(srv), None)
    s.delete(srv)
    s.flush()


def rotate_token(s: Session, server_id: int) -> str:
    """Eski token hemen geçersiz. shortcut: geçiş dönemi yok; kiracı önce yeni token'ı sunucusuna kurmalı."""
    srv = _server(s, server_id)
    if srv.auth != McpAuth.TOKEN:
        raise InvalidInputError("Anahtarsız sunucunun token'ı yok")
    before = _state(srv)
    srv.token_version += 1
    s.flush()
    audit.record(s, audit.MCP_ROTATED, "mcp_server", srv.id, before, _state(srv))
    return endpoint(srv).token


def refresh_tools(s: Session, server_id: int, *, fetch=None) -> McpServer:
    """Sunucudan araç listesini alır. Artık listede olmayan açık araç izin listesinden düşer.
    Hata: last_error yazılır (mesajı mcp_client üretir, token içermez) ve McpUnavailable yükselir."""
    srv = _server(s, server_id)
    srv.last_checked_at = datetime.now(UTC)
    try:
        tools = (fetch or mcp_client.list_tools)(endpoint(srv))
    except McpUnavailable as e:
        srv.last_error = e.message[:500]
        s.flush()
        raise
    writes = {t["name"] for t in srv.tools if t.get("read_only") is not True}
    srv.tools, srv.last_error = tools, None
    # Onaylı araç sonradan "salt okunur" ilan edilirse onay kapısı sessizce kalkmasın: OWNER yeniden açar.
    names = {t["name"] for t in tools if not (t.get("read_only") is True and t["name"] in writes)}
    srv.enabled_tools = [n for n in srv.enabled_tools if n in names]
    s.flush()
    return srv


def set_enabled_tools(s: Session, server_id: int, names: list[str]) -> McpServer:
    srv = _server(s, server_id)
    names = list(dict.fromkeys(names))
    known = {t["name"] for t in srv.tools}
    for n in names:
        if n not in known:
            raise InvalidInputError(f"'{n}' bu sunucunun araç listesinde yok; önce araçları getir")
        if tool_name(srv.name, n) is None:
            raise InvalidInputError(f"'{n}' adı ajan araç adı kuralına uymuyor (en fazla 64 karakter, a-z 0-9 _ -)")
    others = sum(len(o.enabled_tools) for o in list_servers(s) if o.id != srv.id)
    if others + len(names) > MAX_TOOLS:
        raise ConflictError(f"Toplam en fazla {MAX_TOOLS} dış araç açılabilir")
    before = _state(srv)
    srv.enabled_tools = names
    s.flush()
    audit.record(s, audit.MCP_TOOLS, "mcp_server", srv.id, before, _state(srv))
    return srv


def external_labels(s: Session, agent_names) -> dict[str, dict]:
    """İz görünümü için: '<sunucu>__<araç>' → görünen sunucu adı + araç adı + son bilinen açıklama.
    Sunucu silinmişse kayıt yok (panel ham adı gösterir)."""
    wanted = {n: n.split("__", 1) for n in agent_names if n and "__" in n}
    if not wanted:
        return {}
    servers = {srv.name: srv for srv in s.scalars(select(McpServer).where(
        McpServer.name.in_({server for server, _ in wanted.values()})))}
    out = {}
    for full, (server, tool) in wanted.items():
        srv = servers.get(server)
        if srv is None:
            continue
        desc = next((t.get("description") or "" for t in srv.tools if isinstance(t, dict) and t.get("name") == tool), "")
        out[full] = {"server": srv.label, "tool": tool, "description": desc}
    return out
