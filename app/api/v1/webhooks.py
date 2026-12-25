"""Webhook uçları ve teslimatlar (Aşama 5a). Sadece sahip: adres kiracının sistemine veri çıkarır."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import SessionDep, require
from app.models.enums import Role
from app.models.tables import WebhookEndpoint
from app.schemas.common import ApiResponse, ok
from app.schemas.webhook import (
    DeliveryOut,
    EndpointCreated,
    EndpointIn,
    EndpointOut,
    EndpointPatch,
    SecretOut,
)
from app.services import webhooks

router = APIRouter(prefix="/webhooks", tags=["webhooks"], dependencies=[Depends(require(Role.OWNER))])


@router.get("", response_model=ApiResponse[list[EndpointOut]])
def list_endpoints(s: SessionDep):
    return ok([EndpointOut.model_validate(e) for e in s.query(WebhookEndpoint).order_by(WebhookEndpoint.id)])


@router.post("", response_model=ApiResponse[EndpointCreated])
def create(body: EndpointIn, s: SessionDep):
    ep, secret = webhooks.create_endpoint(s, body.url, body.events)
    return ok(EndpointCreated(**EndpointOut.model_validate(ep).model_dump(), secret=secret))


@router.patch("/{endpoint_id}", response_model=ApiResponse[EndpointOut])
def update(endpoint_id: int, body: EndpointPatch, s: SessionDep):
    return ok(EndpointOut.model_validate(webhooks.update_endpoint(s, endpoint_id, **body.model_dump(exclude_none=True))))


@router.delete("/{endpoint_id}", response_model=ApiResponse[None])
def delete(endpoint_id: int, s: SessionDep):
    webhooks.delete_endpoint(s, endpoint_id)
    return ok(None)


@router.post("/{endpoint_id}/rotate", response_model=ApiResponse[SecretOut])
def rotate(endpoint_id: int, s: SessionDep):
    return ok(SecretOut(secret=webhooks.rotate(s, endpoint_id)))


@router.post("/{endpoint_id}/test", response_model=ApiResponse[DeliveryOut])
def send_test(endpoint_id: int, s: SessionDep):
    return ok(DeliveryOut.model_validate(webhooks.send_test(s, endpoint_id)))


@router.get("/{endpoint_id}/deliveries", response_model=ApiResponse[list[DeliveryOut]])
def deliveries(endpoint_id: int, s: SessionDep, before: uuid.UUID | None = None,
               limit: Annotated[int, Query(ge=1, le=200)] = 50):
    return ok([DeliveryOut.model_validate(d) for d in webhooks.list_deliveries(s, endpoint_id, before, limit)])


@router.post("/deliveries/{delivery_id}/resend", response_model=ApiResponse[DeliveryOut])
def resend(delivery_id: uuid.UUID, s: SessionDep):
    return ok(DeliveryOut.model_validate(webhooks.resend(s, delivery_id)))
