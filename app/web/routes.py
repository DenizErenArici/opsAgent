"""Panel sayfaları (HTML). Servisleri doğrudan çağırır; iş kuralı burada değil, serviste."""
import os
import uuid
from enum import StrEnum
from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.deps import SessionDep, check_csrf, require
from app.api.v1.agent import action_out, run_out
from app.core.errors import ConflictError, InvalidTransitionError, NotFoundError
from app.models.enums import (
    TICKET_TRANSITIONS,
    ArticleKind,
    ArticleStatus,
    MessageKind,
    Priority,
    Role,
    TicketCategory,
    TicketStatus,
)
from app.schemas.article import ArticleIn
from app.services import actions as actions_service
from app.services import agent_runs
from app.services import articles as articles_service
from app.services import customers as customers_service
from app.services import plans as plans_service
from app.services import tickets as tickets_service
from app.web.templating import templates

# Swagger'da görünmesin (o JSON API için); her durum değiştiren istekte CSRF kontrolü.
router = APIRouter(include_in_schema=False, dependencies=[Depends(check_csrf)])

PAGE_SIZE = 50


def is_partial(request: Request) -> bool:
    """HTMX isteği ise sadece parça döneriz. Tarayıcı "geri" ile geçmişten sayfa
    isterse (history restore) tam sayfa gerekir; yoksa sayfa yarım görünür."""
    h = request.headers
    return h.get("HX-Request") == "true" and h.get("HX-History-Restore-Request") != "true"


def render(request: Request, page: str, partial: str, context: dict):
    template = partial if is_partial(request) else page
    response = templates.TemplateResponse(request, template, context)
    # Aynı adres HTMX'e parça, tarayıcıya tam sayfa döner; önbellek ikisini karıştırmasın.
    response.headers["Vary"] = "HX-Request"
    return response


def parse_enum(enum_cls: type[StrEnum], raw: str | None, bad: list[str]):
    """Panelde geçersiz filtre sayfayı 422 ile bozmasın: yok sayılır ve uyarı gösterilir."""
    if not raw:
        return None
    try:
        return enum_cls(raw)
    except ValueError:
        bad.append(raw)
        return None


@router.get("/")
def home():
    return RedirectResponse("/tickets")


@router.get("/plans")
def plans_page(request: Request, s: SessionDep):
    return templates.TemplateResponse(request, "plans.html",
                                      {"plans": plans_service.list_plans(s)})


@router.get("/tickets")
def tickets_page(
    request: Request,
    s: SessionDep,
    status: str | None = None,
    category: str | None = None,
    priority: str | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
):
    bad: list[str] = []
    st = parse_enum(TicketStatus, status, bad)
    cat = parse_enum(TicketCategory, category, bad)
    pri = parse_enum(Priority, priority, bad)

    # Bir fazlasını iste: gelirse "sonraki sayfa" var demektir (toplam sayım sorgusuna gerek yok).
    rows = tickets_service.search_tickets(s, status=st, category=cat, priority=pri, q=q or None,
                                          limit=PAGE_SIZE + 1, offset=(page - 1) * PAGE_SIZE)
    filters = {"status": st, "category": cat, "priority": pri, "q": q}

    def query(p: int) -> str:
        return urlencode({**{k: v for k, v in filters.items() if v}, "page": p})

    return render(request, "tickets.html", "_ticket_table.html", {
        "tickets": rows[:PAGE_SIZE],
        "has_next": len(rows) > PAGE_SIZE,
        "page": page,
        "f": filters,
        "query": query,
        "warning": f"Geçersiz filtre yok sayıldı: {', '.join(bad)}" if bad else None,
        "statuses": list(TicketStatus),
        "categories": list(TicketCategory),
        "priorities": list(Priority),
    })


# ---------- Talep detayı ----------


def detail_context(s: Session, ticket_id: int, **extra) -> dict:
    ticket = tickets_service.get_ticket(s, ticket_id)  # yoksa NotFoundError -> 404 sayfası
    _, plan = customers_service.get_customer_with_plan(s, ticket.customer_id)
    return {
        "t": ticket,
        "plan": plan,
        # Formda sadece izinli hedefler gösterilir; kuralın kendisi serviste.
        "allowed_statuses": sorted(TICKET_TRANSITIONS[ticket.status]),
        "priorities": list(Priority),
        **extra,
    }


@router.get("/tickets/{ticket_id}")
def ticket_detail(ticket_id: int, request: Request, s: SessionDep):
    return templates.TemplateResponse(request, "ticket_detail.html", detail_context(s, ticket_id))


@router.post("/tickets/{ticket_id}/update", dependencies=[Depends(require(Role.AGENT))])
def ticket_update(
    ticket_id: int,
    request: Request,
    s: SessionDep,
    status: Annotated[str, Form()] = "",
    priority: Annotated[str, Form()] = "",
):
    bad: list[str] = []
    new_status = parse_enum(TicketStatus, status, bad)
    new_priority = parse_enum(Priority, priority, bad)
    message: dict = {}
    if bad:
        message["status_error"] = f"Geçersiz değer: {', '.join(bad)}"
    else:
        try:
            tickets_service.update_ticket(s, ticket_id, status=new_status, priority=new_priority)
            message["status_ok"] = "Talep güncellendi."
        except InvalidTransitionError as e:
            # Hata sayfası değil: kutu yerinde kalır, altında kırmızı mesaj çıkar.
            # Servis hiçbir şeyi değiştirmeden önce kontrol ettiği için geri alınacak bir şey yok.
            message["status_error"] = e.message
    return render(request, "ticket_detail.html", "_ticket_status.html",
                  detail_context(s, ticket_id, **message))


@router.post("/tickets/{ticket_id}/notes", dependencies=[Depends(require(Role.AGENT))])
def ticket_add_note(
    ticket_id: int,
    request: Request,
    s: SessionDep,
    author: Annotated[str, Form()] = "",
    body: Annotated[str, Form()] = "",
):
    extra: dict = {"note_author": author.strip()}
    if not author.strip() or not body.strip():
        extra["note_error"] = "Ad ve not boş olamaz."
    else:
        tickets_service.add_message(s, ticket_id, kind=MessageKind.INTERNAL_NOTE,
                                    author=author.strip()[:100], body=body.strip())
    return render(request, "ticket_detail.html", "_messages.html",
                  detail_context(s, ticket_id, **extra))


# ---------- Makaleler ----------

ARTICLE_FIELDS = ("title", "slug", "kind", "status", "body")
# Pydantic hata mesajları İngilizce; formda alan adıyla Türkçe gösteriyoruz.
FIELD_NAMES = {"title": "Başlık", "slug": "Slug", "kind": "Tür", "status": "Durum", "body": "Metin"}


@router.get("/articles")
def articles_page(request: Request, s: SessionDep, status: str | None = None,
                  kind: str | None = None):
    bad: list[str] = []
    st = parse_enum(ArticleStatus, status, bad)
    kd = parse_enum(ArticleKind, kind, bad)
    return render(request, "articles.html", "_article_table.html", {
        "articles": articles_service.list_articles(s, status=st, kind=kd),
        "f": {"status": st, "kind": kd},
        "warning": f"Geçersiz filtre yok sayıldı: {', '.join(bad)}" if bad else None,
        "statuses": list(ArticleStatus),
        "kinds": list(ArticleKind),
    })


def _form_page(request: Request, form: dict, article_id: int | None = None,
               errors: list[str] | None = None):
    return templates.TemplateResponse(request, "article_form.html", {
        "form": form, "article_id": article_id, "errors": errors or [],
        "statuses": list(ArticleStatus), "kinds": list(ArticleKind),
    })


def _save_article(request: Request, s: Session, form: dict, article_id: int | None):
    """Formu doğrular ve kaydeder. Hata varsa formu, yazılanlar kaybolmadan, mesajla geri döner."""
    try:
        data = ArticleIn(**form)
    except ValidationError as e:
        errors = [f"{FIELD_NAMES.get(str(err['loc'][0]), err['loc'][0])}: geçersiz değer"
                  + (" (küçük harf, rakam ve tire; 3-100 karakter)" if err["loc"][0] == "slug" else "")
                  for err in e.errors()]
        return _form_page(request, form, article_id, errors)
    try:
        if article_id is None:
            article = articles_service.create_article(s, data)
        else:
            article = articles_service.update_article(s, article_id, data)
    except ConflictError as e:
        return _form_page(request, form, article_id, [e.message])
    # Post/Redirect/Get: sayfa yenilenince form tekrar gönderilmesin.
    return RedirectResponse(f"/articles/{article.id}", status_code=303)


@router.get("/articles/new")
def article_new_form(request: Request):
    form = {"title": "", "slug": "", "kind": ArticleKind.HELP, "status": ArticleStatus.DRAFT,
            "body": ""}
    return _form_page(request, form)


@router.post("/articles/new", dependencies=[Depends(require(Role.AGENT))])
def article_create(request: Request, s: SessionDep, title: Annotated[str, Form()] = "",
                   slug: Annotated[str, Form()] = "", kind: Annotated[str, Form()] = "",
                   status: Annotated[str, Form()] = "", body: Annotated[str, Form()] = ""):
    form = dict(zip(ARTICLE_FIELDS, (title, slug.strip(), kind, status, body)))
    return _save_article(request, s, form, None)


@router.get("/articles/{article_id}")
def article_view(article_id: int, request: Request, s: SessionDep):
    return templates.TemplateResponse(request, "article_view.html",
                                      {"a": articles_service.get_article(s, article_id)})


@router.get("/articles/{article_id}/edit")
def article_edit_form(article_id: int, request: Request, s: SessionDep):
    a = articles_service.get_article(s, article_id)
    return _form_page(request, {f: getattr(a, f) for f in ARTICLE_FIELDS}, article_id)


@router.post("/articles/{article_id}/edit", dependencies=[Depends(require(Role.AGENT))])
def article_update(article_id: int, request: Request, s: SessionDep,
                   title: Annotated[str, Form()] = "", slug: Annotated[str, Form()] = "",
                   kind: Annotated[str, Form()] = "", status: Annotated[str, Form()] = "",
                   body: Annotated[str, Form()] = ""):
    articles_service.get_article(s, article_id)  # yoksa 404 sayfası
    form = dict(zip(ARTICLE_FIELDS, (title, slug.strip(), kind, status, body)))
    return _save_article(request, s, form, article_id)


# ---------- Ajan ----------


def _agent_page(request: Request, s: Session, error: str | None = None, question: str = ""):
    return templates.TemplateResponse(request, "agent.html", {
        "runs": agent_runs.recent_runs(s),
        "pending": [action_out(s, a) for a in actions_service.list_pending(s)],
        # Sadece ad gösteriliyor: modeli kurmak (anahtar kontrolü) sayfayı düşürmesin.
        "model_name": os.environ.get("AGENT_MODEL", "mock"),
        "error": error, "question": question,
    })


@router.get("/agent")
def agent_page(request: Request, s: SessionDep):
    return _agent_page(request, s)


@router.post("/agent/runs", dependencies=[Depends(require(Role.AGENT))])
def agent_start(request: Request, s: SessionDep, question: Annotated[str, Form()] = ""):
    if not question.strip():
        return _agent_page(request, s, error="Görev boş olamaz.")
    run = agent_runs.create_run(s, question.strip()[:2000])
    return RedirectResponse(f"/agent/runs/{run.id}", status_code=303)


def _run_page(request: Request, s: Session, run_id: uuid.UUID, error: str | None = None):
    run = agent_runs.get_run(s, run_id)
    if run is None:
        raise NotFoundError(f"Run {run_id} bulunamadı")
    return templates.TemplateResponse(request, "agent_run.html",
                                      {"run": run_out(s, run), "error": error})


@router.get("/agent/runs/{run_id}")
def agent_run_page(run_id: uuid.UUID, request: Request, s: SessionDep):
    return _run_page(request, s, run_id)


@router.post("/agent/actions/{action_id}/{decision}", dependencies=[Depends(require(Role.APPROVER))])
def agent_decide(action_id: uuid.UUID, decision: Literal["approve", "reject"], request: Request,
                 s: SessionDep, note: Annotated[str, Form()] = ""):
    action = actions_service.get(s, action_id)
    who = request.state.principal.display  # karar veren: giriş yapan kişi (formdan değil)
    try:
        if decision == "approve":
            actions_service.approve(s, action_id, who)
        else:
            actions_service.reject(s, action_id, who, note[:1000])
    except (ValueError, InvalidTransitionError) as e:
        return _run_page(request, s, action.run_id, error=getattr(e, "message", str(e)))
    agent_runs.enqueue_continue(s, action.run_id)
    return RedirectResponse(f"/agent/runs/{action.run_id}", status_code=303)
