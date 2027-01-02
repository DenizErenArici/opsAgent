"""Uygulama giriş noktası: python -m uvicorn app.main:app --reload

/api/v1/... JSON API (Swagger: /docs), /app React panel, diğerleri giriş ve müşteri sayfaları (HTML).
"""
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.errors import register_error_handlers
from app.api.v1 import api_router
from app.core import config
from app.core.admission import AdmissionGate
from app.core.netsec import install_log_redaction
from app.core.security_headers import security_headers
from app.web.auth_routes import router as auth_router
from app.web import spa
from app.web.widget_routes import router as widget_router

app = FastAPI(
    title="OpsAgent",
    description="Çok kiracılı destek operasyon paneli ve onay kapılı AI ajanı",
    version="0.1.0",
    # Gövde kimlik kontrolünden önce okunur: sınır olmasa giriş yapmamış biri istediği kadar veri yükletirdi.
    # En büyüğü CSV (2 MB); dosyadan makale yolu kendi sınırını koyar (app/api/v1/data_io.py).
    max_body_size=3 * 1024 * 1024,
)
# uvicorn log ayarını uygulamayı yüklemeden önce yapar; handler'lar burada hazır.
install_log_redaction()
register_error_handlers(app)
# Sıra: en son eklenen en dışta çalışır. Host kontrolü en dışta: yanlış Host başlığı hiçbir koda ulaşmaz
# (Host başlığıyla üretilen adreslere zehirli alan adı girmesin).
app.middleware("http")(security_headers)
# Kabul kapısı host kontrolünün içinde: yanlış Host'lu istek kapıda yer kaplamaz.
app.add_middleware(AdmissionGate)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS)
app.include_router(api_router, prefix="/api/v1")
app.include_router(auth_router)
app.include_router(widget_router)
spa.mount(app)  # React panel /app (frontend/dist)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "web" / "static"),
          name="static")
