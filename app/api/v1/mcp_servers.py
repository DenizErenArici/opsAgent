"""Dış MCP sunucuları (DECISIONS #55). Sadece sahip: ajana dış sistem araçları açar."""
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.agent.mcp_client import McpUnavailable
from app.api.deps import SessionDep, require
from app.models.enums import Role
from app.models.tables import McpServer
from app.schemas.common import ApiResponse, fail, ok
from app.schemas.mcp import (
    ServerCreated,
    ServerIn,
    ServerOut,
    ServerPatch,
    TokenOut,
    ToolInfo,
    ToolsIn,
)
from app.services import mcp_servers as svc

router = APIRouter(prefix="/mcp-servers", tags=["mcp"], dependencies=[Depends(require(Role.OWNER))])


def _out(srv: McpServer) -> ServerOut:
    tools = [ToolInfo(name=t["name"], description=(t.get("description") or "")[:500], read_only=t.get("read_only"),
                      agent_name=svc.tool_name(srv.name, t["name"])) for t in srv.tools]
    return ServerOut(id=srv.id, name=srv.name, label=srv.label, url=srv.url, auth=str(srv.auth), token_version=srv.token_version,
                     active=srv.active, enabled_tools=list(srv.enabled_tools), tools=tools,
                     last_checked_at=srv.last_checked_at, last_error=srv.last_error, created_at=srv.created_at)


@router.get("", response_model=ApiResponse[list[ServerOut]])
def list_servers(s: SessionDep):
    return ok([_out(x) for x in svc.list_servers(s)])


@router.post("", response_model=ApiResponse[ServerCreated])
def create(body: ServerIn, s: SessionDep):
    srv, token = svc.create_server(s, body.label, body.url, body.auth)
    s.refresh(srv)  # created_at veritabanından
    return ok(ServerCreated(**_out(srv).model_dump(), token=token))


@router.patch("/{server_id}", response_model=ApiResponse[ServerOut])
def update(server_id: int, body: ServerPatch, s: SessionDep):
    return ok(_out(svc.update_server(s, server_id, **body.model_dump(exclude_none=True))))


@router.delete("/{server_id}", response_model=ApiResponse[None])
def delete(server_id: int, s: SessionDep):
    svc.delete_server(s, server_id)
    return ok(None)


@router.post("/{server_id}/rotate", response_model=ApiResponse[TokenOut])
def rotate(server_id: int, s: SessionDep):
    return ok(TokenOut(token=svc.rotate_token(s, server_id)))


@router.post("/{server_id}/refresh", response_model=ApiResponse[ServerOut])
def refresh(server_id: int, s: SessionDep):
    # Ulaşılamazsa normal cevap döner (istisna değil): istek commit olur, last_error panelde görünür.
    try:
        return ok(_out(svc.refresh_tools(s, server_id)))
    except McpUnavailable as e:
        return JSONResponse(status_code=502, content=fail(e.code, e.message))


@router.put("/{server_id}/tools", response_model=ApiResponse[ServerOut])
def set_tools(server_id: int, body: ToolsIn, s: SessionDep):
    return ok(_out(svc.set_enabled_tools(s, server_id, body.names)))
