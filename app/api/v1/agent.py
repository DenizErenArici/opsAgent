import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import SessionDep, require
from app.core.auth import Principal
from app.core.errors import NotFoundError
from app.models.enums import ROLE_RANK, ActionStatus, Role, RunStatus
from app.models.tables import AgentRun, PendingAction
from app.schemas.agent import (
    ActionOut,
    CancelOut,
    DecisionOut,
    NoteIn,
    RejectIn,
    ResolveIn,
    RunCreate,
    RequestOut,
    RunOut,
    RunSummary,
    Signal,
    SourceOut,
    StepOut,
    SuggestionOut,
)
from app.schemas.common import ApiResponse, ok
from app.services import actions, agent_runs, audit, external_actions, mcp_servers, traces
from app.services import suggestions as suggestions_service
from app.services import tickets as tickets_service

router = APIRouter(prefix="/agent", tags=["agent"])
Approver = Annotated[Principal, Depends(require(Role.APPROVER))]


def action_out(s: Session, a: PendingAction) -> ActionOut:
    try:
        desc = actions.describe(s, a)
    except NotFoundError:  # hedef kayıt sonradan silinmiş olabilir; kutu yine açılsın
        desc = {"target": "?", "field": a.tool_name, "old": "?", "new": str(a.args)}
    return ActionOut(id=a.id, run_id=a.run_id, tool_name=a.tool_name, args=a.args,
                     reason=a.reason, status=a.status, decided_by=a.decided_by,
                     decided_at=a.decided_at, decision_note=a.decision_note,
                     external=a.external is not None, result=(a.external or {}).get("result"),
                     undoable=a.status == ActionStatus.EXECUTED and a.external is None and bool(a.undo),
                     undone=audit.stamp(s, "action", a.id, audit.ACTION_UNDONE) if a.status == ActionStatus.UNDONE else None,
                     done_before=actions.done_before(s, a),
                     created_at=a.created_at, **desc)


def _total(values):
    """Bilinen değerlerin toplamı; hiç bilinen yoksa None (0 değil: 'bedava' ile 'bilinmiyor' ayrı)."""
    known = [v for v in values if v is not None]
    return sum(known) if known else None


def _cost_total(steps):
    """Model çağrısı olan (token'ı kayıtlı) bir adımın maliyeti bilinmiyorsa toplam da bilinmiyor:
    fiyatı tabloda olmayan Gemini adımı + Ollama 0 = "$0" görünmesin (DECISIONS #21)."""
    if any(st.input_tokens is not None and st.cost_usd is None for st in steps):
        return None
    return _total(st.cost_usd for st in steps)


def run_out(s: Session, run: AgentRun) -> RunOut:
    pending = s.scalars(select(PendingAction).where(PendingAction.run_id == run.id)
                        .order_by(PendingAction.created_at)).all()
    sources = traces.sources(run.steps, run.answer or "")
    return RunOut(id=run.id, question=run.question, model=run.model, status=run.status,
                  answer=run.answer, created_at=run.created_at, finished_at=run.finished_at,
                  started_by=run.started_by, ticket_id=run.target_ticket_id,
                  failure_code=run.failure_code,
                  cancelled=audit.stamp(s, "run", run.id, audit.RUN_CANCELLED) if run.status == RunStatus.CANCELLED else None,
                  input_tokens=_total(st.input_tokens for st in run.steps),
                  output_tokens=_total(st.output_tokens for st in run.steps),
                  cost_usd=_cost_total(run.steps),
                  steps=[StepOut.model_validate(st) for st in run.steps],
                  pending_actions=[action_out(s, a) for a in pending],
                  signals=[Signal(**x) for x in traces.signals(run.steps, [(a.tool_name, a.status) for a in pending],
                                                               run.failure_code, run.answer or "")],
                  sources=[SourceOut(**x) for x in sources],
                  requests=[RequestOut(**x) for x in traces.requests(run.requests, sources)],
                  external_tools=mcp_servers.external_labels(s, {st.tool_name for st in run.steps}))


@router.post("/runs", response_model=ApiResponse[RunOut], dependencies=[Depends(require(Role.AGENT))])
def create_run(payload: RunCreate, request: Request, s: SessionDep):
    p = request.state.principal
    if payload.ticket_id is not None:
        tickets_service.get_ticket(s, payload.ticket_id)  # yoksa 404 (kiracı filtresi: başka şirketinki de yok)
    return ok(run_out(s, agent_runs.create_run(s, payload.question, p.display, p.user_id,
                                               target_ticket_id=payload.ticket_id)))


@router.get("/runs", response_model=ApiResponse[list[RunSummary]])
def list_runs(request: Request, s: SessionDep, mine: bool = False,
              limit: Annotated[int, Query(ge=1, le=100)] = 20,
              status: RunStatus | None = None, model: Annotated[str | None, Query(max_length=200)] = None,
              failure_code: Annotated[str | None, Query(max_length=32)] = None, flagged: bool = False,
              before: datetime | None = None, ticket_id: int | None = None):
    """Son görevler (iz listesi): başlatan, kararlar, adım toplamları ve işaretler. before: imleç.
    mine: oturumdaki kullanıcının başlattıkları (API anahtarının kullanıcısı yok: mine boş liste döner)."""
    p = request.state.principal
    if mine and p.user_id is None:
        return ok([])
    rows = traces.list_runs(s, limit=limit, user_id=p.user_id if mine else None, status=status, model=model,
                            failure_code=failure_code, flagged=flagged, before=before, ticket_id=ticket_id)
    return ok([RunSummary(id=r.id, question=r.question, model=r.model, status=r.status,
                          started_by=r.started_by, created_at=r.created_at, finished_at=r.finished_at,
                          failure_code=r.failure_code,
                          decisions=[DecisionOut.model_validate(a) for a in row["decided"]],
                          steps=row["steps"], latency_ms=row["latency_ms"], input_tokens=row["input_tokens"],
                          output_tokens=row["output_tokens"], cost_usd=row["cost_usd"],
                          signals=[Signal(**x) for x in row["signals"]])
               for row in rows for r in [row["run"]]])


@router.get("/runs/{run_id}", response_model=ApiResponse[RunOut])
def get_run(run_id: uuid.UUID, s: SessionDep):
    run = agent_runs.get_run(s, run_id)
    if run is None:
        raise NotFoundError(f"Run {run_id} bulunamadı")
    return ok(run_out(s, run))


@router.post("/runs/{run_id}/cancel", response_model=ApiResponse[CancelOut])
def cancel_run(run_id: uuid.UUID, payload: NoteIn, s: SessionDep, who: Annotated[Principal, Depends(require(Role.AGENT))]):
    """Çalışan ya da onay bekleyen görevden vazgeç: kendi görevin; onay yetkisi olan herkesinkinden."""
    run = agent_runs.cancel_run(s, run_id, who.display, note=payload.note,
                                any_run=ROLE_RANK[who.role] >= ROLE_RANK[Role.APPROVER])
    return ok(CancelOut(question=agent_runs.original_question(run), ticket_id=run.target_ticket_id))


@router.get("/suggestions", response_model=ApiResponse[list[SuggestionOut]], dependencies=[Depends(require(Role.AGENT))])
def list_suggestions(s: SessionDep):
    """Görev kutusundaki silik öneri; sadece görev başlatabilen rollere."""
    return ok([SuggestionOut(**x) for x in suggestions_service.suggestions(s)])


@router.get("/pending-actions", response_model=ApiResponse[list[ActionOut]])
def list_pending(s: SessionDep):
    return ok([action_out(s, a) for a in actions.list_pending(s)])


@router.post("/pending-actions/{action_id}/approve", response_model=ApiResponse[ActionOut])
def approve(action_id: uuid.UUID, s: SessionDep, who: Approver):
    action = actions.approve(s, action_id, who.display)
    agent_runs.enqueue_continue(s, action.run_id)
    return ok(action_out(s, action))


@router.post("/pending-actions/{action_id}/reject", response_model=ApiResponse[ActionOut])
def reject(action_id: uuid.UUID, payload: RejectIn, s: SessionDep, who: Approver):
    action = actions.reject(s, action_id, who.display, payload.note)
    agent_runs.enqueue_continue(s, action.run_id)
    return ok(action_out(s, action))


@router.post("/pending-actions/{action_id}/undo", response_model=ApiResponse[ActionOut])
def undo(action_id: uuid.UUID, payload: NoteIn, s: SessionDep, who: Approver):
    """Uygulanan iç işlemi geri al; dış sisteme giden işlem ve sonradan değişmiş kayıt 409."""
    return ok(action_out(s, actions.undo(s, action_id, who.display, payload.note)))


@router.post("/pending-actions/{action_id}/resolve", response_model=ApiResponse[ActionOut])
def resolve(action_id: uuid.UUID, payload: ResolveIn, s: SessionDep, who: Approver):
    """Dış işlem gitti ama cevabı gelmedi: yapılmış, yapılmamış ya da aynı anahtarla yeniden gönder."""
    return ok(action_out(s, external_actions.resolve(s, action_id, payload.outcome, who.display)))
