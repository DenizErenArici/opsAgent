"""Mail (DECISIONS #78). Kurallar sadece sahibin: müşteri mailini dışarıya gönderecek adresi belirler.

Gelen mailleri herkes görür: her mail zaten bir taleptir, iletmeyi onaylayan da burada karar verir."""
from fastapi import APIRouter, Depends

from app.api.deps import SessionDep, require
from app.models.enums import Role
from app.schemas.common import ApiResponse, ok
from app.schemas.mail_rule import MailOut, RuleIn, RuleOut, TryIn, TryOut
from app.services import mail_intake, mail_rules

router = APIRouter(prefix="/mail-rules", tags=["mail"], dependencies=[Depends(require(Role.OWNER))])
inbox_router = APIRouter(prefix="/mails", tags=["mail"])


@inbox_router.get("", response_model=ApiResponse[list[MailOut]])
def inbox(s: SessionDep):
    return ok([MailOut(**m) for m in mail_intake.inbox(s)])


@router.get("", response_model=ApiResponse[list[RuleOut]])
def list_rules(s: SessionDep):
    return ok([RuleOut.model_validate(r) for r in mail_rules.list_rules(s)])


@router.post("", response_model=ApiResponse[RuleOut])
def create(body: RuleIn, s: SessionDep):
    return ok(RuleOut.model_validate(mail_rules.save_rule(s, None, **body.model_dump())))


@router.post("/try", response_model=ApiResponse[TryOut])
def try_mail(body: TryIn, s: SessionDep):
    ticket, run = mail_intake.receive(s, mail_intake.MailIn(**body.model_dump()))
    return ok(TryOut(ticket_id=ticket.id, run_id=str(run.id) if run else None))


@router.put("/{rule_id}", response_model=ApiResponse[RuleOut])
def update(rule_id: int, body: RuleIn, s: SessionDep):
    return ok(RuleOut.model_validate(mail_rules.save_rule(s, rule_id, **body.model_dump())))


@router.delete("/{rule_id}", response_model=ApiResponse[None])
def delete(rule_id: int, s: SessionDep):
    mail_rules.delete_rule(s, rule_id)
    return ok(None)
