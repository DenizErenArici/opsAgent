"""Ekip (Aşama 6a): üyeler, roller, davetler. Sadece sahip; üyelik yazmaları SQL fonksiyonlarında."""
from fastapi import APIRouter, BackgroundTasks, Depends, Request

from app.api.deps import SessionDep, require
from app.models.enums import Role
from app.schemas.common import ApiResponse, ok
from app.schemas.team import InviteIn, InviteOut, MemberOut, RoleIn, TeamOut
from app.services import outbox, team

router = APIRouter(prefix="/team", tags=["team"], dependencies=[Depends(require(Role.OWNER))])


@router.get("", response_model=ApiResponse[TeamOut])
def get_team(s: SessionDep):
    return ok(TeamOut(members=[MemberOut(**m) for m in team.members(s)],
                      invites=[InviteOut.model_validate(i) for i in team.pending(s)]))


# Demoda sadece @demo.invalid ve e-posta giden kutusuna (team.invite, outbox.send_mail): kimseye e-posta gitmez.
@router.post("/invites", response_model=ApiResponse[InviteOut])
def create_invite(body: InviteIn, s: SessionDep, request: Request, tasks: BackgroundTasks):
    p = request.state.principal
    inv, token = team.invite(s, body.email, body.role, p.display)
    outbox.send_mail(s, *team.invite_mail(inv, token, p.tenant_name), later=tasks)  # demo: kutuya; değilse cevaptan sonra
    return ok(InviteOut.model_validate(inv))


@router.delete("/invites/{invite_id}", response_model=ApiResponse[None])
def revoke_invite(invite_id: int, s: SessionDep):
    team.revoke(s, invite_id)
    return ok(None)


@router.patch("/members/{user_id}", response_model=ApiResponse[None])
def set_role(user_id: int, body: RoleIn, s: SessionDep):
    team.set_role(s, user_id, body.role)
    return ok(None)


@router.delete("/members/{user_id}", response_model=ApiResponse[None])
def remove_member(user_id: int, s: SessionDep):
    team.remove(s, user_id)
    return ok(None)
