from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import RequestPrincipal, require_roles
from app.core.errors import AppError
from app.domains.audit.service import record_audit_event
from app.domains.auth.models import Role
from app.domains.customers.models import CustomerCreditSettings
from app.domains.finance.ar_service import compute_ar_aging, generate_overdue_reminders
from app.domains.finance.service import lock_customer
from app.domains.notifications.models import Notification

router = APIRouter(prefix="/v1/admin", tags=["admin-debts"])


class AgingRowResponse(BaseModel):
    customer_id: uuid.UUID
    shop_name: str
    contact_person: str
    phone: str
    whatsapp: str | None
    balance: Decimal
    advance_balance: Decimal
    not_due: Decimal
    overdue_1_7: Decimal
    overdue_8_14: Decimal
    overdue_15_30: Decimal
    overdue_31_plus: Decimal
    total_overdue: Decimal
    max_days_overdue: int
    whatsapp_reminder_url: str
    credit_limit: Decimal
    available_credit: Decimal
    credit_policy: str
    override_until: datetime | None
    earliest_unpaid_date: date | None
    next_due_date: date | None
    next_due_amount: Decimal
    locale: str


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    customer_id: uuid.UUID | None
    channel: str
    notification_type: str
    locale: str
    title: str
    body: str
    whatsapp_url: str | None
    status: str
    created_at: datetime


class CreditOverrideRequest(BaseModel):
    hours: int = Field(ge=0, le=24 * 30)
    reason: str = Field(min_length=3, max_length=1000)


class NotificationStatusRequest(BaseModel):
    status: Literal["SENT", "DISMISSED"]


@router.get("/debts/aging", response_model=list[AgingRowResponse])
async def get_ar_aging_ep(
    as_of_date: date | None = Query(default=None),
    overdue_only: bool = Query(default=False),
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[AgingRowResponse]:
    rows = await compute_ar_aging(db, tenant_id=principal.tenant_id, as_of_date=as_of_date)
    if overdue_only:
        rows = [r for r in rows if r.total_overdue > Decimal("0.00")]
    return [AgingRowResponse(**r.__dict__) for r in rows]


@router.post("/debts/reminders/generate", response_model=list[NotificationResponse])
async def generate_reminders_ep(
    as_of_date: date | None = Query(default=None),
    include_all: bool = Query(default=False),
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> list[NotificationResponse]:
    notifs = await generate_overdue_reminders(
        db, tenant_id=principal.tenant_id, as_of_date=as_of_date, include_all=include_all
    )
    return [NotificationResponse.model_validate(n) for n in notifs]


@router.post("/customers/{customer_id}/credit-override")
async def credit_override_ep(
    customer_id: uuid.UUID,
    payload: CreditOverrideRequest,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await lock_customer(db, tenant_id=principal.tenant_id, customer_id=customer_id)
    cs = (
        await db.execute(
            select(CustomerCreditSettings).where(
                CustomerCreditSettings.tenant_id == principal.tenant_id,
                CustomerCreditSettings.customer_id == customer_id,
            )
        )
    ).scalar_one_or_none()
    if cs is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Credit settings not found")
    before = cs.override_until.isoformat() if cs.override_until else None
    cs.override_until = datetime.now(UTC) + timedelta(hours=payload.hours) if payload.hours else None
    cs.override_reason = payload.reason.strip()
    cs.override_by_user_id = principal.actor_id
    after = cs.override_until.isoformat() if cs.override_until else None
    await record_audit_event(
        db, tenant_id=principal.tenant_id, actor_user_id=principal.actor_id, actor_type="STAFF",
        actor_role=principal.role.value, action="CREDIT_OVERRIDE_SET", entity_type="customer",
        entity_id=customer_id, before_state={"override_until": before},
        after_state={"override_until": after}, reason=cs.override_reason,
    )
    await db.commit()
    return {"customer_id": str(customer_id), "override_until": after}


@router.get("/notifications", response_model=list[NotificationResponse])
async def list_notifications_ep(
    status_filter: str | None = Query(default=None, alias="status"),
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[NotificationResponse]:
    stmt = select(Notification).where(Notification.tenant_id == principal.tenant_id)
    if status_filter:
        stmt = stmt.where(Notification.status == status_filter)
    rows = (await db.execute(stmt.order_by(Notification.created_at.desc()).limit(200))).scalars().all()
    return [NotificationResponse.model_validate(r) for r in rows]


@router.patch("/notifications/{notification_id}", response_model=NotificationResponse)
async def update_notification_ep(
    notification_id: uuid.UUID,
    payload: NotificationStatusRequest,
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> NotificationResponse:
    n = (
        await db.execute(
            select(Notification).where(Notification.tenant_id == principal.tenant_id, Notification.id == notification_id)
        )
    ).scalar_one_or_none()
    if n is None:
        raise AppError("NOT_FOUND", status_code=404)
    n.status = payload.status
    await db.commit()
    return NotificationResponse.model_validate(n)
