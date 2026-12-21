"""Her cevaba güvenlik başlıkları (spec §6.4).

CSP katı: script ve stil sadece kendi dosyalarımızdan; satır içi <script>, style= ve onclick= çalışmaz.
Bir XSS açığı olsa bile enjekte edilen script yürümez. /docs ve /redoc (Swagger) CDN'den ve satır içi
script'le yüklenir: orada CSP yok, diğer başlıklar var.
"""
from fastapi import Request

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
HEADERS = {
    "Strict-Transport-Security": "max-age=31536000",  # tarayıcı sadece https üzerinden gelince uygular
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "DENY",  # eski tarayıcılar için; yenileri frame-ancestors'a bakar
}
NO_CSP = ("/docs", "/redoc")


async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.update(HEADERS)
    if not request.url.path.startswith(NO_CSP):
        response.headers["Content-Security-Policy"] = CSP
    return response
