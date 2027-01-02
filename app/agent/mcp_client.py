"""Dış MCP sunucusu istemcisi (DECISIONS #55): araç listesi + araç çağrısı, senkron köprü.

Ajan döngüsü senkron, resmî SDK (mcp 2.x) asenkron: her işlem `anyio.run` ile kendi olay döngüsünde,
kendi bağlantısıyla çalışır (worker iş parçacığı ya da senkron API ucu; açık döngü içinden çağrılmaz).
shortcut: her çağrıda yeni bağlantı + initialize; gecikme ölçülüp çok olursa run boyunca açık oturum.

Güvenlik: her HTTP isteği `PinnedTransport`'tan geçer: adres `egress.check_url` ile kontrol edilir, bağlantı
kontrol edilen IP'ye kurulur (Host + TLS SNI asıl ad), yönlendirme izlenmez. Token sadece istek başlığında;
hata mesajları bizim yazdığımız metindir, token içermez.
"""
import json
from contextlib import asynccontextmanager
from dataclasses import dataclass

import anyio
import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from mcp_types import CallToolResult, PaginatedRequestParams

from app.core import egress
from app.core.errors import AppError

MAX_TEXT = 4000   # modele giden dış çıktı üst sınırı
MAX_BYTES = 5_000_000  # tek HTTP cevabı; sıkıştırılmış cevap kabul edilmez (küçük gelip GB'lara açılabilir)
MAX_PAGES = 10    # araç listesi sayfalaması: kötü sunucu sonsuz imleç vermesin


@dataclass(frozen=True)
class Endpoint:
    url: str
    token: str | None = None


class McpUnavailable(AppError):
    code = "MCP_UNAVAILABLE"
    status = 502


class _Capped(httpx2.AsyncByteStream):
    def __init__(self, inner):
        self.inner = inner

    async def __aiter__(self):
        total = 0
        async for chunk in self.inner:
            total += len(chunk)
            if total > MAX_BYTES:
                raise egress.UnsafeUrl("Sunucunun cevabı çok büyük.")
            yield chunk

    async def aclose(self) -> None:
        await self.inner.aclose()


class PinnedTransport(httpx2.AsyncBaseTransport):
    """Her istekte adresi kontrol eder ve bağlantıyı kontrol edilen IP'ye kurar (egress.safe_request'in eşi)."""

    def __init__(self, inner: httpx2.AsyncBaseTransport | None = None, resolve=None):
        self.inner = inner or httpx2.AsyncHTTPTransport()
        self.resolve = resolve

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        name = request.url.host
        ip = await anyio.to_thread.run_sync(lambda: egress.check_url(str(request.url), resolve=self.resolve))
        request.url = request.url.copy_with(host=ip)
        request.headers["connection"] = "close"  # havuz anahtarı IP: başka adın TLS bağlantısı paylaşılmasın
        request.extensions = {**request.extensions, "sni_hostname": name}
        request.headers["accept-encoding"] = "identity"
        response = await self.inner.handle_async_request(request)  # host başlığı istemcinin koyduğu asıl ad
        if response.headers.get("content-encoding", "identity") != "identity":
            await response.aclose()
            raise egress.UnsafeUrl("Sunucu sıkıştırılmış cevap gönderdi; sıkıştırmayı kapatın.")
        response.stream = _Capped(response.stream)
        return response

    async def aclose(self) -> None:
        await self.inner.aclose()


@asynccontextmanager
async def _open(ep: Endpoint):
    """Başlatılmış ClientSession verir. Testler bu fonksiyonu bellek içi taşımayla değiştirir."""
    headers = {"authorization": f"Bearer {ep.token}"} if ep.token else {}
    async with (
        httpx2.AsyncClient(transport=PinnedTransport(), headers=headers, follow_redirects=False,
                           timeout=httpx2.Timeout(10)) as http,
        streamable_http_client(ep.url, http_client=http) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        yield session


def _reason(e: BaseException) -> str:
    """Hata zincirinden kısa, token içermeyen neden (ExceptionGroup'un ilk yaprağı)."""
    while isinstance(e, BaseExceptionGroup) and e.exceptions:
        e = e.exceptions[0]
    if isinstance(e, TimeoutError):
        return "zaman aşımı"
    if isinstance(e, egress.UnsafeUrl):
        return str(e)
    if isinstance(e, MCPError):  # SDK 401/403'ü de buna çevirir; sunucunun metni dış veri, gösterilmez
        return "sunucu isteği reddetti; token ya da adres yanlış olabilir"
    return type(e).__name__


def _run(ep: Endpoint, timeout: float, work):
    async def go():
        with anyio.fail_after(timeout):
            async with _open(ep) as session:
                return await work(session)
    return anyio.run(go)


def list_tools(ep: Endpoint, *, timeout: float = 10) -> list[dict]:
    async def work(session: ClientSession):
        tools, cursor = [], None
        for _ in range(MAX_PAGES):
            page = await session.list_tools(params=PaginatedRequestParams(cursor=cursor) if cursor else None)
            tools += page.tools
            if not (cursor := page.next_cursor):
                break
        return tools

    try:
        tools = _run(ep, timeout, work)
    except Exception as e:  # noqa: BLE001 — her türlü bağlantı/protokol hatası kullanıcıya tek mesaj
        raise McpUnavailable(f"MCP sunucusuna ulaşılamadı ({_reason(e)}).") from None
    return [{"name": t.name, "description": t.description or "", "input_schema": t.input_schema,
             "read_only": t.annotations.read_only_hint if t.annotations else None} for t in tools]


def _content(result: CallToolResult) -> dict:
    text = "\n".join(c.text for c in result.content if getattr(c, "type", None) == "text")
    if not text and result.structured_content is not None:
        text = json.dumps(result.structured_content, ensure_ascii=False)
    out = {"content": text[:MAX_TEXT], "truncated": len(text) > MAX_TEXT}
    if result.is_error:
        out["is_error"] = True
    return out


def send_write(ep: Endpoint, name: str, args: dict, *, key: str, timeout: float = 30) -> tuple[str, str]:
    """Onaylanmış yazma, tek deneme. Dönüş (sonuç, metin): done | refused (sunucu hata döndü) |
    not_sent (çağrı başlamadı) | unknown (çağrı başladı, cevap yok). Asla fırlatmaz.
    key: tekrar önleme anahtarı, `_meta.idempotencyKey`; MCP'nin resmî standardı değil, sunucu yok sayabilir."""
    started, result = False, None

    async def work(session: ClientSession):
        nonlocal started, result
        started = True
        result = await session.call_tool(name, args, meta={"idempotencyKey": key})

    try:
        _run(ep, timeout, work)
    except Exception as e:  # noqa: BLE001
        if result is None:  # cevap geldiyse kapanış hatası sonucu değiştirmez
            return "unknown" if started else "not_sent", _reason(e)
    if not isinstance(result, CallToolResult):
        return "unknown", "desteklenmeyen cevap"
    out = _content(result)
    return "refused" if out.get("is_error") else "done", out["content"]


def call_tool(ep: Endpoint, name: str, args: dict, *, timeout: float = 15) -> dict:
    """Asla fırlatmaz: bizim tarafın hatası {"error"}, sunucunun araç hatası content + is_error."""
    try:
        result = _run(ep, timeout, lambda session: session.call_tool(name, args))
    except Exception as e:  # noqa: BLE001
        return {"error": f"Dış araç çağrılamadı ({_reason(e)})."}
    if not isinstance(result, CallToolResult):
        return {"error": "Dış araç desteklenmeyen bir cevap döndü."}
    return _content(result)
