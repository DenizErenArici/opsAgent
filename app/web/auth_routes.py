"""Panel girişi: e-posta kodu, şirket seçimi, çıkış (spec §6.3, plan 1b Task 3).

Giriş öncesi CSRF: oturum yokken "çift gönderim" (double submit). GET /login rastgele bir değeri
hem çereze hem forma koyar; POST ikisini karşılaştırır. Başka site formu gönderebilir ama
bizim çerezimizi okuyamaz, değeri bilemez. Girişten sonra oturumun kendi csrf_token'ı kullanılır.
"""
import secrets
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Form, Request
from fastapi.responses import RedirectResponse

from app.api.deps import PublicSessionDep
from app.core import config
from app.core.auth import SESSION_COOKIE
from app.core.errors import ForbiddenError, NotFoundError
from app.core.netsec import client_ip, same_token
from app.core.ratelimit import CODE_PER_EMAIL, CODE_PER_IP, VERIFY_PER_EMAIL, VERIFY_PER_IP, PostgresRateLimiter
from app.models.tables import AuthSession, Tenant
from app.services import auth
from app.web.templating import templates

router = APIRouter(include_in_schema=False)

PRE_COOKIE = "__Host-opsagent_precsrf"
# __Host- öneki tarayıcıya şunu zorlar: Secure, Path=/, Domain yok. Alt alan adı ya da
# http bağlantısı bu çerezi yazamaz/ezemez.
_COOKIE_FLAGS = dict(httponly=True, secure=True, samesite="lax", path="/")

INVALID_CODE = "Kod geçersiz ya da süresi dolmuş. Tekrar deneyin ya da yeni kod isteyin."
TOO_MANY = "Çok fazla deneme. Birkaç dakika sonra tekrar deneyin."
# 403: form başka bir siteden ya da eski bir sayfadan gelmiş (CSRF token tutmadı).
STALE_FORM = "Form süresi dolmuş. Sayfayı yenileyip tekrar deneyin."


ROLE_NAMES = {"OWNER": "Sahip", "APPROVER": "Onaylayan", "AGENT": "Temsilci", "VIEWER": "İzleyici"}
ROLE_NOTES = {"OWNER": "her şeyi yönetir, denetim kaydını görür",
              "APPROVER": "ajanın önerilerini onaylar ya da reddeder",
              "AGENT": "talepleri yanıtlar, taslakları düzenler",
              "VIEWER": "sadece okur"}
_STEP = {"login.html": 1, "login_code.html": 2, "select_tenant.html": 3}


def _page(request: Request, name: str, context: dict, status: int = 200):
    context = {"step": _STEP.get(name, 1), "session_hours": int(config.SESSION_ABSOLUTE.total_seconds() // 3600), **context}
    response = templates.TemplateResponse(request, name, context, status_code=status)
    response.headers["Cache-Control"] = "no-store"  # giriş sayfaları önbelleğe girmesin
    return response


def _check_pre(request: Request, token: str) -> None:
    if not same_token(request.cookies.get(PRE_COOKIE), token):
        raise ForbiddenError(STALE_FORM)


def _key(email: str) -> str:
    """Sayaç anahtarında e-postanın özeti: uzunluk sabit (kolon 200), tabloda düz adres durmaz."""
    return auth.sha256_hex(email)


def _current(s, request: Request) -> AuthSession | None:
    return auth.load_session(s, request.cookies.get(SESSION_COOKIE))


@router.get("/login")
def login_form(request: Request):
    token = request.cookies.get(PRE_COOKIE) or secrets.token_urlsafe(32)
    response = _page(request, "login.html", {"csrf_token": token})
    response.set_cookie(PRE_COOKIE, token, max_age=3600, **_COOKIE_FLAGS)
    return response


@router.post("/login")
def login_request(request: Request, s: PublicSessionDep, tasks: BackgroundTasks,
                  email: Annotated[str, Form(max_length=254)], csrf_token: Annotated[str, Form()]):
    _check_pre(request, csrf_token)
    email = auth.normalize_email(email)
    limiter = PostgresRateLimiter(s)
    # İkisi de her istekte sayılır (kayıtlı olsun olmasın): sayaç da e-postanın varlığını ele vermez.
    ip_ok = limiter.hit(f"code:ip:{client_ip(request)}", *CODE_PER_IP)
    email_ok = limiter.hit(f"code:email:{_key(email)}", *CODE_PER_EMAIL)
    if not (ip_ok and email_ok):
        return _page(request, "login.html", {"csrf_token": csrf_token, "error": TOO_MANY}, 429)
    if mail := auth.request_code(s, email):
        tasks.add_task(auth.send_login_mail, *mail)  # cevaptan (ve commit'ten) sonra
    # Yönlendirme yok: e-posta adres çubuğuna ve geçmişe girmez. Cevap kayıtlı/kayıtsız aynı.
    return _page(request, "login_code.html", {"csrf_token": csrf_token, "email": email})


@router.post("/login/verify")
def login_verify(request: Request, s: PublicSessionDep,
                 email: Annotated[str, Form(max_length=254)], code: Annotated[str, Form(max_length=12)],
                 csrf_token: Annotated[str, Form()]):
    _check_pre(request, csrf_token)
    email = auth.normalize_email(email)
    limiter = PostgresRateLimiter(s)
    ip_ok = limiter.hit(f"verify:ip:{client_ip(request)}", *VERIFY_PER_IP)
    if not (limiter.hit(f"verify:email:{_key(email)}", *VERIFY_PER_EMAIL) and ip_ok):
        return _page(request, "login_code.html",
                     {"csrf_token": csrf_token, "email": email, "error": TOO_MANY}, 429)
    user = auth.verify_code(s, email, code)
    if user is None:
        return _page(request, "login_code.html",
                     {"csrf_token": csrf_token, "email": email, "error": INVALID_CODE})
    # Oturum sabitleme (session fixation) önlemi: girişte her zaman yeni token; eskisi iptal.
    if old := _current(s, request):
        auth.revoke(s, old)
    token, session = auth.create_session(s, user, client_ip(request), request.headers.get("user-agent"))
    target = "/app" if session.tenant_id is not None else "/select-tenant"
    response = RedirectResponse(target, status_code=303)
    response.set_cookie(SESSION_COOKIE, token, max_age=int(config.SESSION_ABSOLUTE.total_seconds()),
                        **_COOKIE_FLAGS)
    return response


@router.get("/select-tenant")
def select_tenant_form(request: Request, s: PublicSessionDep):
    session = _current(s, request)
    if session is None:
        return RedirectResponse("/login", status_code=303)
    roles = {m.tenant_id: str(m.role) for m in auth.memberships_of(s, session.user_id)}
    tenants = s.query(Tenant).filter(Tenant.id.in_(roles)).order_by(Tenant.name).all()
    return _page(request, "select_tenant.html", {"csrf_token": session.csrf_token,
                                                 "companies": [(t, roles[t.id]) for t in tenants],
                                                 "role_names": ROLE_NAMES, "role_notes": ROLE_NOTES})


@router.post("/select-tenant")
def select_tenant(request: Request, s: PublicSessionDep,
                  tenant_id: Annotated[int, Form()], csrf_token: Annotated[str, Form()]):
    session = _current(s, request)
    if session is None:
        return RedirectResponse("/login", status_code=303)
    if not same_token(session.csrf_token, csrf_token):
        raise ForbiddenError(STALE_FORM)
    if tenant_id not in {m.tenant_id for m in auth.memberships_of(s, session.user_id)}:
        raise NotFoundError("Bu şirkette üyeliğiniz yok.")  # 403 değil: şirketin varlığı da gizli
    session.tenant_id = tenant_id
    return RedirectResponse("/app", status_code=303)


@router.post("/logout")
def logout(request: Request, s: PublicSessionDep, csrf_token: Annotated[str, Form()]):
    session = _current(s, request)
    if session is not None:
        if not same_token(session.csrf_token, csrf_token):
            raise ForbiddenError(STALE_FORM)
        auth.revoke(s, session)
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE, **_COOKIE_FLAGS)
    return response
