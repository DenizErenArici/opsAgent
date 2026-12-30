"""React panel (Aşama 3): frontend/dist'i /app altında sunar. Derlenmiş dosyalar statik; kimlik
API'de (çerez + CSRF başlığı, app/core/auth.py). Bilinmeyen /app/... adresleri index.html'e düşer
(istemci tarafı yönlendirme). CSP 'self' ile uyumlu: Vite derlemesi satır içi script üretmez."""
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
router = APIRouter(include_in_schema=False)


@router.get("/")
def landing():
    """Tanıtım sayfası (frontend/landing.html): herkese açık, veri yok, API çağırmaz."""
    page = DIST / "landing.html"
    if not page.exists():
        return PlainTextResponse("Tanıtım sayfası derlenmemiş: frontend klasöründe 'npm run build'.", status_code=404)
    return FileResponse(page, headers={"Cache-Control": "no-cache"})


@router.get("/app")
@router.get("/app/{path:path}")
def spa(path: str = ""):
    index = DIST / "index.html"
    # Kök dosyalar (favicon.svg): istek yolu diske sorulmaz, klasördeki adlarla karşılaştırılır. Windows'ta
    # "\\sunucu\paylasim" yolunu sormak bile o sunucuya bağlanırdı (DECISIONS #71).
    file = next((f for f in DIST.iterdir() if f.name == path and f.is_file()), None) if DIST.is_dir() else None
    if file:
        return FileResponse(file)
    if not index.exists():
        return PlainTextResponse("React panel derlenmemiş: frontend klasöründe 'npm run build'.", status_code=404)
    return FileResponse(index, headers={"Cache-Control": "no-cache"})


def mount(app: FastAPI) -> None:
    # Dosya adları içerik özetli (index-3f2a.js): uzun önbellek güvenli. Klasör yoksa (derleme
    # yapılmamış) bağlama atlanır; /app yine açıklayıcı 404 döner.
    if (DIST / "assets").is_dir():
        app.mount("/app/assets", StaticFiles(directory=DIST / "assets"), name="spa-assets")
    app.include_router(router)
