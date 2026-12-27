from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import RequestPrincipal, require_roles
from app.domains.auth.models import Role
from app.domains.finance.ar_service import compute_ar_aging, generate_overdue_reminders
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
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> list[NotificationResponse]:
    notifs = await generate_overdue_reminders(
        db, tenant_id=principal.tenant_id, as_of_date=as_of_date
    )
    return [NotificationResponse.model_validate(n) for n in notifs]


@router.get("/notifications", response_model=list[NotificationResponse])
async def list_notifications_ep(
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[NotificationResponse]:
    rows = (
        await db.execute(
            select(Notification)
            .where(Notification.tenant_id == principal.tenant_id)
            .order_by(Notification.created_at.desc())
            .limit(200)
        )
    ).scalars().all()
    return [NotificationResponse.model_validate(r) for r in rows]
