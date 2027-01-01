"""Dış MCP araçları (DECISIONS #55): kiracının açtığı araçlar, önbellekteki şemadan (kurulumda ağ yok).

Ajan adı `<sunucu>__<araç>`; açıklama `[Dış sistem: <sunucu>] ` önekli. Çağrı build_tools::bind_external'dan
geçer (etiket reddi, şema doğrulama, anahtarsız modda PII kapısı, injection notu, güvenilmeyen işaretleme).
"""
from dataclasses import dataclass

import jsonschema
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.mcp_client import Endpoint
from app.models.enums import McpAuth
from app.models.tables import McpServer

MAX_DESC = 500  # kötü/uzun açıklama her adımda modelin girdisini şişirmesin


@dataclass(frozen=True)
class ExternalTool:
    server_id: int
    server: str
    tool: str
    auth: McpAuth
    endpoint: Endpoint
    description: str
    schema: dict
    read_only: bool  # False: onay gerekir (services/external_actions.py)


def _usable(schema) -> bool:
    if not isinstance(schema, dict) or schema.get("type", "object") != "object":
        return False
    try:
        jsonschema.Draft202012Validator.check_schema(schema)
    except jsonschema.SchemaError:
        return False
    return True


def external_tools(s: Session) -> dict[str, ExternalTool]:
    from app.services.mcp_servers import (  # döngüsel import: servis mcp_client'ı kullanır
        endpoint,
        tool_name,
    )

    out: dict[str, ExternalTool] = {}
    for srv in s.scalars(select(McpServer).where(McpServer.active.is_(True)).order_by(McpServer.id)):
        cached = {t["name"]: t for t in srv.tools if isinstance(t, dict) and "name" in t}
        for name in srv.enabled_tools:
            t = cached.get(name)
            full = tool_name(srv.name, name)
            if t is None or full is None or not _usable(t.get("input_schema")):
                continue
            desc = f"[Dış sistem: {srv.name}] {(t.get('description') or '')[:MAX_DESC]}"
            out[full] = ExternalTool(srv.id, srv.name, name, srv.auth, endpoint(srv), desc, t["input_schema"],
                                     t.get("read_only") is True)
    return out
