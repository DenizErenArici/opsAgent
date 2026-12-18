"""Uygulama giriş noktası: python -m uvicorn app.main:app --reload

/api/v1/... JSON API (Swagger: /docs), diğer adresler panel sayfaları (HTML).
"""
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.errors import register_error_handlers
from app.api.v1 import api_router
from app.web.routes import router as web_router

app = FastAPI(
    title="OpsAgent",
    description="Çok kiracılı destek operasyon paneli ve onay kapılı AI ajanı",
    version="0.1.0",
)
register_error_handlers(app)
app.include_router(api_router, prefix="/api/v1")
app.include_router(web_router)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "web" / "static"),
          name="static")
