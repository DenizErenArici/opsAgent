"""Müşteriye açık widget sayfaları (Aşama 5b, spec §6.2). Giriş yok: kiracı widget anahtarından bulunur,
sonra oturum o kiracıya bağlanır (RLS). Kendi iskeletleri var (widget_base.html)."""
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import PublicSessionDep
from app.core import config, ratelimit
from app.core.errors import ForbiddenError, NotFoundError
from app.core.netsec import client_ip
from app.core.tenancy import set_tenant
from app.models.enums import MessageKind, TenantKind, TicketCategory
from app.models.enums import ArticleKind, ArticleStatus
from app.models.tables import Article, Tenant, WidgetConfig
from app.schemas.common import ok
from app.core.ratelimit import PostgresRateLimiter
from app.core.errors import TooManyRequestsError
from app.services import docs, intake, widget
from app.web.templating import templates

router = APIRouter(include_in_schema=False)

TEXT = {
    "tr": {"title": "Destek", "close": "Kapat", "write": "Bize yazın", "email": "E-posta", "name": "Adınız",
           "company": "Şirket", "subject": "Konu", "category": "Konu türü", "message": "Mesajınız",
           "send": "Gönder", "error": "Gönderilemedi. Biraz sonra tekrar deneyin.",
           "search": "Sorunuzu yazın", "found": "Bu makaleler yardımcı olabilir", "notFound": "Bulamadınız mı? Bize yazın",
           "back": "Geri",
           "doneTitle": "E-postanızı kontrol edin", "doneSent": "Bağlantıyı şu adrese gönderdik:",
           "doneNext": "E-postadaki bağlantıyı açın; talebinizi ve cevaplarımızı oradan takip edersiniz. "
                       "Birkaç dakikada gelmezse istenmeyen (spam) klasörüne bakın.",
           "devMail": "Geliştirme modu: e-posta gönderilmedi, sunucu konsoluna yazıldı.",
           "demoMail": "Demo: e-posta gönderilmedi, panelde Giden kutusuna düştü.",
           "again": "Yeni talep gönder",
           "categories": {"BILLING": "Fatura", "PAYMENT": "Ödeme", "INTEGRATION": "Entegrasyon",
                          "ACCOUNT": "Hesap", "OTHER": "Diğer"}},
    "en": {"title": "Support", "close": "Close", "write": "Write to us", "email": "Email", "name": "Your name",
           "company": "Company", "subject": "Subject", "category": "Topic", "message": "Your message",
           "send": "Send", "error": "Could not send. Please try again later.",
           "search": "Type your question", "found": "These articles may help", "notFound": "Not found? Write to us",
           "back": "Back",
           "doneTitle": "Check your email", "doneSent": "We sent the link to:",
           "doneNext": "Open the link in the email to follow your request and our replies. "
                       "If it does not arrive in a few minutes, check your spam folder.",
           "devMail": "Development mode: no email was sent, it was written to the server console.",
           "demoMail": "Demo: no email was sent; it is in the Outbox in the panel.",
           "again": "Send another request",
           "categories": {"BILLING": "Billing", "PAYMENT": "Payment", "INTEGRATION": "Integration",
                          "ACCOUNT": "Account", "OTHER": "Other"}},
}


def render_message(request: Request, status: int, message: str) -> HTMLResponse:
    """Herkese açık yolların hata/bilgi sayfası (panel hata sayfası değil)."""
    return templates.TemplateResponse(request, "widget_message.html", {"message": message}, status_code=status)


def _widget(s, public_key: str) -> tuple[WidgetConfig, Tenant]:
    cfg = widget.public_config(s, public_key)
    if cfg is None:
        raise NotFoundError("Bu destek formu kapalı ya da adresi değişmiş.")
    set_tenant(s, cfg.tenant_id)
    return cfg, s.scalar(select(Tenant).where(Tenant.id == cfg.tenant_id))


def _check_origin(request: Request) -> None:
    # Form sayfası bizim kökenimizde (iframe): istek de oradan gelmeli. Başka site POST atamaz.
    if request.headers.get("origin") != config.BASE_URL:
        raise ForbiddenError("İstek bu formdan gelmedi.")


@router.get("/w/{public_key}")
def form_page(public_key: str, request: Request, s: PublicSessionDep):
    cfg, tenant = _widget(s, public_key)
    request.state.frame_ancestors = list(cfg.allowed_origins)  # security_headers bunu CSP'ye yazar
    response = templates.TemplateResponse(request, "widget_form.html", {
        "key": cfg.public_key, "tenant": tenant.name, "color": cfg.color, "lang": cfg.language,
        "t": TEXT[cfg.language], "categories": list(TicketCategory),
        "stamp": intake.form_stamp(datetime.now(timezone.utc)),
        # e-posta gönderilmiyor: deneyen kişi nereye bakacağını bilsin (demo: Giden kutusu, geliştirme: konsol)
        "dev_mail": config.MAILER == "console", "demo_mail": tenant.kind == TenantKind.DEMO})
    response.headers["Cache-Control"] = "no-store"  # imzalı zaman damgası sayfaya özel
    return response


class SubmitBody(BaseModel):
    # Uzunluk kuralları serviste (Türkçe mesaj); burada sadece aşırı büyük gövdeye üst sınır.
    email: Annotated[str, Field(max_length=500)] = ""
    contact_name: Annotated[str, Field(max_length=500)] = ""
    company_name: Annotated[str, Field(max_length=500)] = ""
    subject: Annotated[str, Field(max_length=1000)] = ""
    body: Annotated[str, Field(max_length=20000)] = ""
    category: Annotated[str, Field(max_length=40)] = ""
    website: Annotated[str, Field(max_length=500)] = ""  # bal küpü
    stamp: Annotated[str, Field(max_length=200)] = ""


@router.post("/w/{public_key}/submit")
def submit(public_key: str, body: SubmitBody, request: Request, s: PublicSessionDep, tasks: BackgroundTasks):
    _check_origin(request)
    _, tenant = _widget(s, public_key)
    intake.submit(s, intake.SubmissionIn(
        email=body.email, contact_name=body.contact_name, company_name=body.company_name, subject=body.subject,
        body=body.body, category=body.category, honeypot=body.website, stamp=body.stamp),
        ip=client_ip(request), tenant_slug=tenant.slug, now=datetime.now(timezone.utc), later=tasks)
    return ok({"message": intake.RECEIVED})


# ---------- Doğrulama ve takip (spec §6.3) ----------
# Adreste kiracı kısa adı: anahtar özeti kiracı tablosunda (RLS), önce kiracı kurulmalı. Widget anahtarı
# değil kısa ad: anahtar yenilense de e-postadaki bağlantılar çalışır.

INVALID_LINK = "Bağlantı geçersiz, kullanılmış ya da süresi dolmuş. Formu yeniden gönderebilirsiniz."
STATUS_TEXT = {"OPEN": "Açık", "IN_PROGRESS": "İnceleniyor", "WAITING": "Sizden yanıt bekleniyor",
               "RESOLVED": "Çözüldü", "WITHDRAWN": "Geri çekildi"}


def _tenant(s, slug: str) -> Tenant:
    tenant = s.scalar(select(Tenant).where(Tenant.slug == slug))
    if tenant is None:
        raise NotFoundError(INVALID_LINK)
    set_tenant(s, tenant.id)
    return tenant


def _private(response):
    # Anahtar adreste: başka siteye Referer ile gitmesin (same-origin), arama motoruna ve önbelleğe girmesin.
    # no-referrer değil: o ilkede tarayıcı form POST'unda 'Origin: null' gönderir, yanıt formu _check_origin'de düşer.
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Robots-Tag"] = "noindex"
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/w/{slug}/verify/{token}")
def verify(slug: str, token: str, request: Request, s: PublicSessionDep, tasks: BackgroundTasks):
    tenant = _tenant(s, slug)
    track = intake.verify(s, token, tenant_slug=tenant.slug, now=datetime.now(timezone.utc), later=tasks)
    if track is None:
        # Hata fırlatmıyoruz: süresi dolan gönderimin EXPIRED durumu commit edilsin.
        return _private(render_message(request, 404, INVALID_LINK))
    return _private(RedirectResponse(f"/t/{tenant.slug}/{track}", status_code=303))


@router.get("/t/{slug}/{token}")
def track(slug: str, token: str, request: Request, s: PublicSessionDep):
    _tenant(s, slug)
    ticket = intake.ticket_for_token(s, token)
    if ticket is None:
        raise NotFoundError(INVALID_LINK)
    # Müşteri sadece kendi mesajlarını ve onaylanmış cevapları görür; taslak, iç not, ajan adımı asla.
    # İlk metin de CUSTOMER mesajı (intake.accept; eski widget talepleri migration ile tamamlandı).
    messages = [{"us": m.kind == MessageKind.REPLY, "at": m.created_at, "body": m.body}
                for m in ticket.messages if m.kind in (MessageKind.CUSTOMER, MessageKind.REPLY)]
    closed = ticket.status in ("RESOLVED", "WITHDRAWN")
    # İlerleme çizgisi: 1 Alındı, 2 İnceleniyor, 3 Cevaplandı. Cevaptan sonra müşteri yazdıysa yeniden 2.
    answered = [m["us"] for m in messages]
    step = 3 if answered[-1:] == [True] else 2 if any(answered) or ticket.status != "OPEN" else 1
    # Müşteri yazdı, ekip henüz bakmadı: talep WAITING kalır ama sıra müşteride değil.
    replied = ticket.status == "WAITING" and answered[-1:] == [False]
    return _private(templates.TemplateResponse(request, "track.html", {
        "ticket": ticket, "messages": messages,
        "status": "Yanıtınız alındı" if replied else STATUS_TEXT.get(ticket.status, ticket.status),
        "lang": "tr", "slug": slug, "token": token, "closed": closed, "step": step}))


@router.post("/t/{slug}/{token}/reply")
def track_reply(slug: str, token: str, request: Request, s: PublicSessionDep, body: Annotated[str, Form()] = ""):
    # CSRF: oturum yok; anahtar adreste (başka site bilemez) + Origin kontrolü.
    _check_origin(request)
    _tenant(s, slug)
    intake.reply(s, token, body, ip=client_ip(request))
    return RedirectResponse(f"/t/{slug}/{token}", status_code=303)


@router.post("/t/{slug}/{token}/withdraw")
def track_withdraw(slug: str, token: str, request: Request, s: PublicSessionDep):
    _check_origin(request)
    _tenant(s, slug)
    intake.withdraw(s, token)
    return RedirectResponse(f"/t/{slug}/{token}", status_code=303)


# ---------- Makale önerisi (spec §6.5) ----------

SUGGEST_MAX = 3


@router.get("/w/{public_key}/suggest")
def suggest(public_key: str, request: Request, s: PublicSessionDep, q: str = ""):
    cfg, _ = _widget(s, public_key)
    # Sayaç sorgu kontrolünden önce: kısa sorguyla da çağrı sayılır (her çağrı bir embedding).
    if not PostgresRateLimiter(s).hit(f"suggest-ip:{cfg.tenant_id}:{intake.ip_hash(client_ip(request))}",
                                      *ratelimit.SUGGEST_PER_IP):
        raise TooManyRequestsError("Çok fazla arama. Biraz sonra tekrar deneyin.")
    q = q.strip()
    if not 3 <= len(q) <= 200:
        return ok([])
    items, seen = [], set()
    for r in docs.search(s, q, k=SUGGEST_MAX * 2, rerank=False):  # yayındaki makaleler (search zaten filtreler)
        if r["kind"] != ArticleKind.HELP or r["slug"] in seen:  # iç politikalar müşteriye önerilmez
            continue
        seen.add(r["slug"])
        items.append({"title": r["ref"].split(" §")[0], "url": f"/w/{cfg.public_key}/a/{r['slug']}"})
    return ok(items[:SUGGEST_MAX])


@router.get("/w/{public_key}/a/{slug}")
def article(public_key: str, slug: str, request: Request, s: PublicSessionDep):
    cfg, tenant = _widget(s, public_key)
    a = s.scalar(select(Article).where(Article.slug == slug, Article.status == ArticleStatus.PUBLISHED,
                                       Article.kind == ArticleKind.HELP))  # iç politika herkese açık değil
    if a is None:
        raise NotFoundError("Makale bulunamadı.")
    request.state.frame_ancestors = list(cfg.allowed_origins)  # widget iframe'inde açılır
    paragraphs = [p.strip() for p in a.body.split("\n\n") if p.strip()]
    return templates.TemplateResponse(request, "widget_article.html", {
        "key": cfg.public_key, "tenant": tenant.name, "color": cfg.color, "lang": cfg.language,
        "t": TEXT[cfg.language], "article": a, "paragraphs": paragraphs})


@router.get("/demo/site")
def demo_site(request: Request, s: PublicSessionDep, key: Annotated[str, Query(max_length=40)] = ""):
    """Demo için OpsAgent'in sunduğu örnek müşteri sitesi: demo şirketinin widget'ı gömülü. Sadece DEMO kiracısı
    (başkasının widget'ını bizim sayfamızda göstermeyiz)."""
    cfg = widget.public_config(s, key)
    tenant = cfg and s.scalar(select(Tenant).where(Tenant.id == cfg.tenant_id))
    if tenant is None or tenant.kind != TenantKind.DEMO:
        raise NotFoundError("Demo sayfası bulunamadı.")
    return templates.TemplateResponse(request, "demo_site.html", {
        "key": cfg.public_key, "tenant": tenant.name, "color": cfg.color, "placement": cfg.placement,
        "origin": config.BASE_URL})
