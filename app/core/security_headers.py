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
    try:
        response = await call_next(request)
    except Exception as exc:
        # Beklenmeyen hata normalde en dış katmanda (ServerErrorMiddleware) cevaplanır, başlıklar kaçar.
        # Aynı işleyiciyi (app/api/errors.py::unexpected_error: loglar, genel mesaj) burada çağırıyoruz.
        response = await request.app.exception_handlers[Exception](request, exc)
    # setdefault: yol kendi değerini koyduysa (takip sayfası Referrer-Policy: no-referrer) o kalır.
    for name, value in HEADERS.items():
        response.headers.setdefault(name, value)
    if not request.url.path.startswith(NO_CSP):
        response.headers["Content-Security-Policy"] = CSP
    # Widget form sayfası (Aşama 5b): kiracının izinli sitelerinde ve bizim kökenimizde ('self': panel önizlemesi)
    # çerçevelenebilir. Liste şemada doğrulanır (app/schemas/widget.py: ';' ve boşluk giremez). Boşsa sadece 'self'.
    ancestors = getattr(request.state, "frame_ancestors", None)
    if ancestors is not None:
        value = " ".join(["'self'", *ancestors])
        response.headers["Content-Security-Policy"] = CSP.replace("frame-ancestors 'none'", f"frame-ancestors {value}")
        if ancestors:
            del response.headers["X-Frame-Options"]  # eski başlık tek köken destekler; modern tarayıcı CSP'ye bakar
        else:
            response.headers["X-Frame-Options"] = "SAMEORIGIN"
    return response
