import argparse
import os

import uvicorn

from examples.billing_mcp.app import http_app

ap = argparse.ArgumentParser(description="Örnek ödeme sistemi MCP sunucusu (DECISIONS #55).")
ap.add_argument("--port", type=int, default=8050)
ap.add_argument("--no-auth", action="store_true", help="token istemez (sadece eval/yerel deneme)")
a = ap.parse_args()
token = None if a.no_auth else os.environ.get("TENANT_MCP_TOKEN")
if not a.no_auth and not token:
    raise SystemExit("TENANT_MCP_TOKEN yok: panelde sunucuyu bağlayınca verilen token'ı ayarla ya da --no-auth kullan.")
uvicorn.run(http_app(token), host="127.0.0.1", port=a.port)
