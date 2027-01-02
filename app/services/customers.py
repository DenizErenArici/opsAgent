"""Müşteri işlemleri. Ajan aracı get_customer_plan da burayı çağıracak."""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.models.tables import Customer, Plan, Subscription
from app.repositories import customers as repo
from app.services import audit


def get_customer_with_plan(s: Session, customer_id: int) -> tuple[Customer, Plan]:
    customer = repo.get(s, customer_id)
    if customer is None:
        raise NotFoundError(f"Müşteri {customer_id} bulunamadı")
    plan = repo.active_plan(s, customer_id)
    if plan is None:
        # Seed ve plan değişikliği akışı bunu engeller; olursa veri bozuktur, sessiz geçmeyelim.
        raise NotFoundError(f"Müşteri {customer_id} için aktif abonelik yok")
    return customer, plan


def get_customer_and_plan(s: Session, customer_id: int) -> tuple[Customer, Plan | None]:
    """Okuma yolları için: widget'tan gelen tanınmayan kişi aboneliksiz müşteri olarak açılır (Aşama 5b);
    burada hata değil 'plan yok' (None). Yazma yolları katı get_customer_with_plan'da kalır."""
    customer = repo.get(s, customer_id)
    if customer is None:
        raise NotFoundError(f"Müşteri {customer_id} bulunamadı")
    return customer, repo.active_plan(s, customer_id)


def with_plans(s: Session, ids: set[int]) -> dict[int, tuple[Customer, Plan]]:
    """get_customer_with_plan'ın toplu hali (liste sayfaları satır başına sorgu atmasın). Aboneliksiz müşteri yok."""
    return {c.id: (c, p) for c, p in s.execute(
        select(Customer, Plan).join(Subscription, Subscription.customer_id == Customer.id)
        .join(Plan, Plan.id == Subscription.plan_id)
        .where(Customer.id.in_(ids), Subscription.ended_at.is_(None)))}


def plan_history(s: Session, customer_id: int) -> list[Subscription]:
    return list(s.scalars(select(Subscription).where(Subscription.customer_id == customer_id)
                          .order_by(Subscription.started_at, Subscription.id)))


def change_plan(s: Session, customer_id: int, plan_code: str, *, changed_by: str,
                reason: str) -> Subscription:
    """Eski aboneliği kapatır, yenisini açar: kim, ne zaman, neden kaydı silinmez (case §3.2).

    Sadece onaylı bekleyen işlemden çağrılır (app/services/actions.py).
    """
    _, current = get_customer_and_plan(s, customer_id)  # None: aboneliksiz (widget), ilk abonelik açılır
    new_plan = s.scalar(select(Plan).where(Plan.code == plan_code))
    if new_plan is None:
        raise NotFoundError(f"Plan {plan_code} bulunamadı")
    if current is not None and new_plan.id == current.id:
        raise ConflictError(f"Müşteri {customer_id} zaten {plan_code} planında")

    now = datetime.now(timezone.utc)
    if current is not None:
        active = s.scalar(select(Subscription).where(Subscription.customer_id == customer_id,
                                                     Subscription.ended_at.is_(None)))
        active.ended_at = now
        s.flush()  # kısmi unique index: yeni aktif satırdan önce eskisi kapanmış olmalı
    sub = Subscription(customer_id=customer_id, plan_id=new_plan.id, started_at=now,
                       changed_by=changed_by, change_reason=reason)
    s.add(sub)
    s.flush()
    audit.record(s, audit.CUSTOMER_PLAN_CHANGED, "customer", customer_id, {"plan": current.code if current else None},
                 {"plan": plan_code, "reason": reason})
    return sub
