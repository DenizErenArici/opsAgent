"""Global hata yakalayıcılar.

/api altındaki istekler {success: false, data: null, error: {...}} JSON'u alır;
panel sayfaları (diğer adresler) aynı hatayı okunabilir bir HTML sayfası olarak görür.
"""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import AppError, AuthRequired
from app.schemas.common import fail

log = logging.getLogger(__name__)

_HTTP_CODES = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}


JSON_PUBLIC = ("/submit", "/suggest")  # widget'ın fetch ile çağırdığı herkese açık uçlar


def _respond(request: Request, status: int, code: str, message: str):
    path = request.url.path
    if path.startswith("/api") or (path.startswith("/w/") and path.endswith(JSON_PUBLIC)):
        return JSONResponse(status_code=status, content=fail(code, message))
    if path.startswith(("/w/", "/t/")):
        from app.web.widget_routes import render_message  # müşteri panel hata sayfasını (menü) görmesin

        return render_message(request, status, message)
    from app.web.templating import render_error  # web katmanı sadece burada gerekli

    return render_error(request, status, message)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AuthRequired)
    async def auth_required(request: Request, exc: AuthRequired):
        if request.url.path.startswith("/api"):
            return JSONResponse(status_code=401, content=fail(exc.code, exc.message),
                                headers={"WWW-Authenticate": "Bearer"})
        if request.headers.get("HX-Request") == "true":
            # HTMX 303'ü sessizce izler ve giriş sayfasını parçanın içine gömer; tam sayfa geçişi iste.
            return Response(status_code=200, headers={"HX-Redirect": exc.location})
        return RedirectResponse(exc.location, status_code=303)

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        return _respond(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # "query.status: Input should be 'OPEN', ..." gibi okunabilir tek satırlar.
        parts = [f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors()]
        return _respond(request, 422, "VALIDATION_ERROR", "; ".join(parts))

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        message = "Aradığınız sayfa bulunamadı." if exc.status_code == 404 else str(exc.detail)
        if request.url.path.startswith("/api"):
            message = str(exc.detail)
        return _respond(request, exc.status_code,
                        _HTTP_CODES.get(exc.status_code, "HTTP_ERROR"), message)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        # Ayrıntı loga gider, istemciye gitmez: stack trace iç yapıyı ve veriyi sızdırabilir.
        log.exception("Beklenmeyen hata", exc_info=exc)
        return _respond(request, 500, "INTERNAL_ERROR", "Beklenmeyen hata")
