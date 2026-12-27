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
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ServiceUnavailableError
from app.core.netsec import client_ip, same_token
from app.core.ratelimit import CODE_PER_EMAIL, CODE_PER_IP, VERIFY_PER_EMAIL, VERIFY_PER_IP, PostgresRateLimiter
from app.models.tables import AuthSession, Tenant
from app.core.tenancy import set_tenant
from app.services import audit, auth, demo, outbox, signup, tenant_fns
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
# Demo hesapları tekrar giriş yapamaz: kabul, açık demo oturumunu kapatıp sahibi demosundan kilitlerdi.
DEMO_SESSION = ("Bu tarayıcıda açık bir demo oturumun var. Daveti burada kabul edersen o oturum kapanır ve geri "
                "açılamaz. Bağlantıyı gizli pencerede aç; kodu Giden kutusundan kopyala.")


ROLE_NAMES = {"OWNER": "Sahip", "APPROVER": "Onaylayan", "AGENT": "Temsilci", "VIEWER": "İzleyici"}
ROLE_NOTES = {"OWNER": "her şeyi yönetir, denetim kaydını görür",
              "APPROVER": "ajanın önerilerini onaylar ya da reddeder",
              "AGENT": "talepleri yanıtlar, taslakları düzenler",
              "VIEWER": "sadece okur"}
_STEP = {"login.html": 1, "login_code.html": 2, "select_tenant.html": 3, "signup.html": 1, "signup_code.html": 2, "invite.html": 1}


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


def _allowed(s, request: Request, prefix: str, email: str, ip_rule, email_rule) -> bool:
    """IP ve e-posta sayaçlarının ikisi de her istekte sayılır (kısa devre yok): sayaç da adresin varlığını ele vermez."""
    limiter = PostgresRateLimiter(s)
    ip_ok = limiter.hit(f"{prefix}:ip:{client_ip(request)}", *ip_rule)
    email_ok = limiter.hit(f"{prefix}:email:{_key(email)}", *email_rule)
    return ip_ok and email_ok


@router.get("/login")
def login_form(request: Request):
    token = _pre_token(request)
    response = _page(request, "login.html", {"csrf_token": token})
    response.set_cookie(PRE_COOKIE, token, max_age=3600, **_COOKIE_FLAGS)
    return response


@router.post("/login")
def login_request(request: Request, s: PublicSessionDep, tasks: BackgroundTasks,
                  email: Annotated[str, Form(max_length=254)], csrf_token: Annotated[str, Form()]):
    _check_pre(request, csrf_token)
    email = auth.normalize_email(email)
    if not _allowed(s, request, "code", email, CODE_PER_IP, CODE_PER_EMAIL):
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
    if not _allowed(s, request, "verify", email, VERIFY_PER_IP, VERIFY_PER_EMAIL):
        return _page(request, "login_code.html",
                     {"csrf_token": csrf_token, "email": email, "error": TOO_MANY}, 429)
    user = auth.verify_code(s, email, code)
    if user is None:
        return _page(request, "login_code.html",
                     {"csrf_token": csrf_token, "email": email, "error": INVALID_CODE})
    return _start_session(request, s, user)


def _pre_token(request: Request) -> str:
    return request.cookies.get(PRE_COOKIE) or secrets.token_urlsafe(32)


def _start_session(request: Request, s, user, tenant_id: int | None = None) -> RedirectResponse:
    """Yeni oturum çerezi (eskisi iptal: oturum sabitleme önlemi) ve panele/şirket seçimine yönlendirme."""
    if old := _current(s, request):
        auth.revoke(s, old)
    token, session = auth.create_session(s, user, client_ip(request), request.headers.get("user-agent"),
                                         tenant_id=tenant_id)
    response = RedirectResponse("/app" if session.tenant_id is not None else "/select-tenant", status_code=303)
    response.set_cookie(SESSION_COOKIE, token, max_age=int(config.SESSION_ABSOLUTE.total_seconds()),
                        **_COOKIE_FLAGS)
    return response


@router.get("/signup")
def signup_form(request: Request):
    token = _pre_token(request)
    response = _page(request, "signup.html", {"csrf_token": token, "form": {}})
    response.set_cookie(PRE_COOKIE, token, max_age=3600, **_COOKIE_FLAGS)
    return response


@router.post("/signup")
def signup_request(request: Request, s: PublicSessionDep, tasks: BackgroundTasks,
                   email: Annotated[str, Form(max_length=254)], company_name: Annotated[str, Form(max_length=400)],
                   csrf_token: Annotated[str, Form()], description: Annotated[str, Form(max_length=1000)] = ""):
    _check_pre(request, csrf_token)
    email = auth.normalize_email(email)
    company_name, description = " ".join(company_name.split()), description.strip()
    form = {"email": email, "company_name": company_name, "description": description}
    error = ("Şirket adı 2-200 karakter olmalı." if not 2 <= len(company_name) <= 200
             else "Açıklama en çok 500 karakter olmalı." if len(description) > 500 else None)
    if error:
        return _page(request, "signup.html", {"csrf_token": csrf_token, "form": form, "error": error}, 422)
    if not _allowed(s, request, "signup:code", email, CODE_PER_IP, CODE_PER_EMAIL):
        return _page(request, "signup.html", {"csrf_token": csrf_token, "form": form, "error": TOO_MANY}, 429)
    # Kayıtlı adrese de gider: cevap ve gönderim her adres için aynı.
    tasks.add_task(auth.send_login_mail, *signup.request(s, email, company_name, description))
    return _page(request, "signup_code.html", {"csrf_token": csrf_token, "email": email})


@router.post("/signup/verify")
def signup_verify(request: Request, s: PublicSessionDep,
                  email: Annotated[str, Form(max_length=254)], code: Annotated[str, Form(max_length=12)],
                  csrf_token: Annotated[str, Form()]):
    _check_pre(request, csrf_token)
    email = auth.normalize_email(email)
    if not _allowed(s, request, "signup:verify", email, VERIFY_PER_IP, VERIFY_PER_EMAIL):
        return _page(request, "signup_code.html", {"csrf_token": csrf_token, "email": email, "error": TOO_MANY}, 429)
    try:
        created = signup.verify(s, email, code)
    except ConflictError as e:  # sahip başına şirket sınırı (create_tenant)
        return _page(request, "signup_code.html", {"csrf_token": csrf_token, "email": email, "error": e.message}, 409)
    user = auth.active_user(s, email) if created else None
    if user is None:
        return _page(request, "signup_code.html", {"csrf_token": csrf_token, "email": email, "error": INVALID_CODE})
    return _start_session(request, s, user, tenant_id=created[0])


@router.post("/demo")
def demo_start(request: Request, s: PublicSessionDep, csrf_token: Annotated[str, Form()]):
    """Demoyu dene: e-posta yok; şablonun kopyası yeni şirket, ziyaretçi OWNER (app/services/demo.py)."""
    _check_pre(request, csrf_token)
    if not PostgresRateLimiter(s).hit(f"demo:ip:{client_ip(request)}", *config.DEMO_PER_IP):
        return _page(request, "login.html", {"csrf_token": csrf_token, "demo_error": TOO_MANY}, 429)
    try:
        tenant_id, user_id = demo.start(s)
    except ServiceUnavailableError as e:  # dolu ya da şablon yok
        return _page(request, "login.html", {"csrf_token": csrf_token, "demo_error": e.message}, 503)
    return _start_session(request, s, auth.user_by_id(s, user_id), tenant_id=tenant_id)


INVITE_INVALID = tenant_fns.MESSAGES["invite_invalid"]


def _invite(s, token: str):
    """Geçerli davet: (tenant_id, şirket adı, e-posta, rol); değilse None (durum dışarıya söylenmez)."""
    rows = tenant_fns.call_rows(s, "invite_lookup", p_token_hash=auth.sha256_hex(token))
    return rows[0] if rows and rows[0].state == "ok" else None


def _invite_page(request: Request, csrf_token: str, inv, stage: str, error: str | None = None, status: int = 200):
    if inv is None:  # kullanılmış, süresi dolmuş, iptal ya da hiç yok: hepsi aynı sayfa
        return _page(request, "invite.html", {"csrf_token": csrf_token, "stage": "invalid", "error": INVITE_INVALID}, 404)
    return _page(request, "invite.html", {"csrf_token": csrf_token, "stage": stage, "tenant_name": inv.tenant_name,
                                          "email": inv.email, "role": ROLE_NAMES[inv.role], "error": error,
                                          "token": request.path_params["token"]}, status)


def _demo_session(s, request: Request, inv) -> bool:
    """Bu tarayıcıda davetteki adresten başka bir demo hesabının oturumu açık mı."""
    current = _current(s, request) if inv is not None else None
    if current is None:
        return False
    email = auth.user_by_id(s, current.user_id).email
    return email.endswith("@" + config.DEMO_EMAIL_DOMAIN) and email != inv.email


@router.get("/invite/{token}")
def invite_form(request: Request, s: PublicSessionDep, token: str):
    csrf = _pre_token(request)
    inv = _invite(s, token)
    response = _invite_page(request, csrf, inv, "start", DEMO_SESSION if _demo_session(s, request, inv) else None)
    response.set_cookie(PRE_COOKIE, csrf, max_age=3600, **_COOKIE_FLAGS)
    return response


@router.post("/invite/{token}")
def invite_send_code(request: Request, s: PublicSessionDep, tasks: BackgroundTasks, token: str,
                     csrf_token: Annotated[str, Form()]):
    """Kod davetteki adrese gider (formdan e-posta alınmaz): bağlantıyı ele geçiren başka adresle kabul edemez."""
    _check_pre(request, csrf_token)
    inv = _invite(s, token)
    if inv is None:
        return _invite_page(request, csrf_token, None, "invalid")
    if not _allowed(s, request, "invite:code", inv.email, CODE_PER_IP, CODE_PER_EMAIL):
        return _invite_page(request, csrf_token, inv, "start", TOO_MANY, 429)
    set_tenant(s, inv.tenant_id)  # demo davetinde kod o demonun giden kutusuna yazılır (RLS)
    mail = auth.issue_code(s, inv.email, f"{config.BASE_URL}/invite/{token}", purpose="INVITE")
    outbox.send_mail(s, *mail, later=tasks)
    return _invite_page(request, csrf_token, inv, "code")


@router.post("/invite/{token}/verify")
def invite_verify(request: Request, s: PublicSessionDep, token: str,
                  code: Annotated[str, Form(max_length=12)], csrf_token: Annotated[str, Form()]):
    _check_pre(request, csrf_token)
    inv = _invite(s, token)
    if inv is None:
        return _invite_page(request, csrf_token, None, "invalid")
    if _demo_session(s, request, inv):
        return _invite_page(request, csrf_token, inv, "code", DEMO_SESSION, 409)
    if not _allowed(s, request, "invite:verify", inv.email, VERIFY_PER_IP, VERIFY_PER_EMAIL):
        return _invite_page(request, csrf_token, inv, "code", TOO_MANY, 429)
    if not auth.check_code(s, inv.email, code, purpose="INVITE") or auth.is_disabled(s, inv.email):
        return _invite_page(request, csrf_token, inv, "code", INVALID_CODE)
    try:
        tenant_id, user_id = tenant_fns.call(s, "accept_invite", p_token_hash=auth.sha256_hex(token), p_email=inv.email)
    except ConflictError:  # aynı anda başka sekmede kabul edildi
        return _invite_page(request, csrf_token, None, "invalid")
    set_tenant(s, tenant_id)
    audit.set_actor(s, inv.email, user_id)
    audit.record(s, "invite.accepted", "user", user_id, after={"email": inv.email, "role": inv.role})
    return _start_session(request, s, auth.active_user(s, inv.email), tenant_id=tenant_id)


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
