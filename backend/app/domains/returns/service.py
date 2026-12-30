from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.domains.audit.service import record_audit_event
from app.domains.auth.models import Role
from app.domains.customers.models import CustomerCreditSettings, ReturnCreditPolicy
from app.domains.dispatch.models import Delivery, DeliveryItem, Driver
from app.domains.finance.service import lock_customer, post_return_credit
from app.domains.orders.models import Order
from app.domains.returns.models import (
    ReturnCondition,
    ReturnItem,
    ReturnRecord,
    ReturnStatus,
    ReturnType,
)
from app.domains.returns.schemas import ReturnCreateRequest, ReturnItemResponse, ReturnResponse


def _q2(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _serialize(rec: ReturnRecord) -> ReturnResponse:
    return ReturnResponse(
        id=rec.id,
        return_number=rec.return_number,
        customer_id=rec.customer_id,
        delivery_id=rec.delivery_id,
        order_id=rec.order_id,
        return_type=rec.return_type,
        status=rec.status,
        reason=rec.reason,
        rejection_reason=rec.rejection_reason,
        total_credit_amount=rec.total_credit_amount,
        requires_financial_credit=rec.requires_financial_credit,
        approved_at=rec.approved_at,
        created_at=rec.created_at,
        items=[ReturnItemResponse.model_validate(i) for i in rec.items],
    )


async def create_return(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    payload: ReturnCreateRequest,
) -> ReturnResponse:
    if payload.return_type not in {t.value for t in ReturnType}:
        raise AppError("VALIDATION_ERROR", status_code=422, detail="Invalid return_type")

    delivery = (
        await db.execute(
            select(Delivery).where(
                Delivery.tenant_id == tenant_id, Delivery.id == payload.delivery_id
            )
        )
    ).scalar_one_or_none()
    if delivery is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Delivery not found")

    order = (
        await db.execute(
            select(Order).where(Order.tenant_id == tenant_id, Order.id == delivery.order_id)
        )
    ).scalar_one()

    if actor_role == Role.DRIVER.value:
        drv_id = (
            await db.execute(select(Driver.id).where(Driver.tenant_id == tenant_id, Driver.user_id == actor_user_id))
        ).scalar_one_or_none()
        if drv_id is None or delivery.driver_id != drv_id:
            raise AppError("FORBIDDEN", status_code=403, detail="Delivery belongs to another driver")

    await lock_customer(db, tenant_id=tenant_id, customer_id=order.customer_id)
    cs = (
        await db.execute(
            select(CustomerCreditSettings).where(
                CustomerCreditSettings.tenant_id == tenant_id,
                CustomerCreditSettings.customer_id == order.customer_id,
            )
        )
    ).scalar_one_or_none()
    if cs is not None and not cs.returns_allowed:
        raise AppError("RETURNS_NOT_ALLOWED", status_code=422, detail="Returns are disabled for this customer")
    policy = cs.return_credit_policy if cs else ReturnCreditPolicy.APPROVAL_REQUIRED.value
    needs_credit = payload.requires_financial_credit and policy != ReturnCreditPolicy.NO_FINANCIAL_RETURN.value
    net_ratio = Decimal("1")
    if delivery.delivered_subtotal > 0 and delivery.delivered_discount > 0:
        net_ratio = (delivery.delivered_subtotal - delivery.delivered_discount) / delivery.delivered_subtotal

    # Row-lock target delivery_items to prevent concurrent over-returns
    di_ids = list({it.delivery_item_id for it in payload.items})
    locked_dis = (
        await db.execute(
            select(DeliveryItem)
            .where(
                DeliveryItem.tenant_id == tenant_id,
                DeliveryItem.delivery_id == delivery.id,
                DeliveryItem.id.in_(di_ids),
            )
            .order_by(DeliveryItem.id.asc())
            .with_for_update()
        )
    ).scalars().all()
    di_map = {di.id: di for di in locked_dis}
    if len(di_map) != len(di_ids):
        raise AppError("NOT_FOUND", status_code=404, detail="Delivery item not found")

    # Compute already returned qty per delivery_item across PENDING + APPROVED returns
    prev_rows = (
        await db.execute(
            select(
                ReturnItem.delivery_item_id,
                func.coalesce(func.sum(ReturnItem.returned_qty), 0),
            )
            .join(ReturnRecord, ReturnRecord.id == ReturnItem.return_id)
            .where(
                ReturnItem.tenant_id == tenant_id,
                ReturnItem.delivery_item_id.in_(di_ids),
                ReturnRecord.status.in_([ReturnStatus.PENDING.value, ReturnStatus.APPROVED.value]),
            )
            .group_by(ReturnItem.delivery_item_id)
        )
    ).all()
    already_returned = {di_id: Decimal(str(qty)) for di_id, qty in prev_rows}

    total_credit = Decimal("0.00")
    new_items: list[ReturnItem] = []
    req_accum: dict[uuid.UUID, Decimal] = {}

    for line in payload.items:
        if line.condition not in {c.value for c in ReturnCondition}:
            raise AppError("VALIDATION_ERROR", status_code=422, detail="Invalid return condition")
        di = di_map[line.delivery_item_id]
        req_accum[di.id] = req_accum.get(di.id, Decimal("0")) + line.returned_qty
        if already_returned.get(di.id, Decimal("0")) + req_accum[di.id] > di.delivered_qty:
            raise AppError(
                "RETURN_EXCEEDS_DELIVERED",
                status_code=422,
                detail="Total returned quantity exceeds delivered quantity",
                extra={
                    "delivery_item_id": str(di.id),
                    "delivered_qty": str(di.delivered_qty),
                    "already_returned": str(already_returned.get(di.id, Decimal("0"))),
                },
            )
        # Price is STRICTLY locked to historical delivery_item.unit_price_snapshot!
        line_credit = _q2(line.returned_qty * di.unit_price_snapshot * net_ratio) if needs_credit else Decimal("0.00")
        total_credit += line_credit
        new_items.append(
            ReturnItem(
                tenant_id=tenant_id,
                delivery_item_id=di.id,
                product_id=di.product_id,
                returned_qty=line.returned_qty,
                unit_price_snapshot=di.unit_price_snapshot,
                line_credit_amount=line_credit,
                condition=line.condition,
            )
        )

    ret_num = f"RET-{datetime.now(UTC).strftime('%y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    rec = ReturnRecord(
        tenant_id=tenant_id,
        return_number=ret_num,
        customer_id=order.customer_id,
        delivery_id=delivery.id,
        order_id=order.id,
        return_type=payload.return_type,
        status=ReturnStatus.PENDING.value,
        reason=payload.reason.strip(),
        total_credit_amount=_q2(total_credit),
        requires_financial_credit=needs_credit,
        created_by_user_id=actor_user_id,
    )
    db.add(rec)
    await db.flush()
    for ni in new_items:
        ni.return_id = rec.id
        db.add(ni)

    if needs_credit and policy == ReturnCreditPolicy.AUTO_ON_DELIVERY.value and rec.return_type == ReturnType.CURRENT_DELIVERY.value:
        rec.status = ReturnStatus.APPROVED.value
        rec.approved_by_user_id = actor_user_id
        rec.approved_at = datetime.now(UTC)
        await post_return_credit(
            db, tenant_id=tenant_id, customer_id=rec.customer_id, order_id=rec.order_id,
            delivery_id=rec.delivery_id, return_id=rec.id, credit_amount=rec.total_credit_amount,
            actor_user_id=actor_user_id,
        )

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="RETURN_CREATED",
        entity_type="return",
        entity_id=rec.id,
        after_state={
            "return_number": ret_num,
            "return_type": rec.return_type,
            "total_credit_amount": str(rec.total_credit_amount),
        },
    )
    await db.commit()
    loaded = (
        await db.execute(
            select(ReturnRecord)
            .options(selectinload(ReturnRecord.items))
            .where(ReturnRecord.id == rec.id)
        )
    ).scalar_one()
    return _serialize(loaded)


async def list_returns(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    status_filter: str | None = None,
    customer_id: uuid.UUID | None = None,
) -> list[ReturnResponse]:
    stmt = (
        select(ReturnRecord)
        .options(selectinload(ReturnRecord.items))
        .where(ReturnRecord.tenant_id == tenant_id)
    )
    if status_filter:
        stmt = stmt.where(ReturnRecord.status == status_filter)
    if customer_id:
        stmt = stmt.where(ReturnRecord.customer_id == customer_id)
    stmt = stmt.order_by(ReturnRecord.created_at.desc()).limit(500)
    rows = (await db.execute(stmt)).scalars().all()
    return [_serialize(r) for r in rows]


async def _lock_return(db: AsyncSession, tenant_id: uuid.UUID, return_id: uuid.UUID) -> ReturnRecord:
    customer_id = (
        await db.execute(
            select(ReturnRecord.customer_id).where(ReturnRecord.tenant_id == tenant_id, ReturnRecord.id == return_id)
        )
    ).scalar_one_or_none()
    if customer_id is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Return not found")
    await lock_customer(db, tenant_id=tenant_id, customer_id=customer_id)
    return (
        await db.execute(
            select(ReturnRecord)
            .options(selectinload(ReturnRecord.items))
            .where(ReturnRecord.tenant_id == tenant_id, ReturnRecord.id == return_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


async def approve_return(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    return_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
) -> ReturnResponse:
    rec = await _lock_return(db, tenant_id, return_id)
    if rec.status != ReturnStatus.PENDING.value:
        raise AppError(
            "RETURN_ALREADY_PROCESSED",
            status_code=409,
            detail=f"Return is already {rec.status}",
        )

    rec.status = ReturnStatus.APPROVED.value
    rec.approved_by_user_id = actor_user_id
    rec.approved_at = datetime.now(UTC)

    # Post immutable RETURN_CREDIT to financial_ledger in the same transaction
    policy = (
        await db.execute(
            select(CustomerCreditSettings.return_credit_policy).where(
                CustomerCreditSettings.tenant_id == tenant_id,
                CustomerCreditSettings.customer_id == rec.customer_id,
            )
        )
    ).scalar_one_or_none()
    if policy == ReturnCreditPolicy.NO_FINANCIAL_RETURN.value:
        rec.requires_financial_credit = False
    if rec.requires_financial_credit:
        await post_return_credit(
            db,
            tenant_id=tenant_id,
            customer_id=rec.customer_id,
            order_id=rec.order_id,
            delivery_id=rec.delivery_id,
            return_id=rec.id,
            credit_amount=rec.total_credit_amount,
            actor_user_id=actor_user_id,
        )

    # STRICT INVARIANT: PRIOR_DELIVERY returns NEVER create positive sellable inventory movements!
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="RETURN_APPROVED",
        entity_type="return",
        entity_id=rec.id,
        after_state={
            "return_number": rec.return_number,
            "return_type": rec.return_type,
            "total_credit_amount": str(rec.total_credit_amount),
        },
    )
    await db.commit()
    return _serialize(rec)


async def reject_return(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    return_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    reason: str,
) -> ReturnResponse:
    rec = await _lock_return(db, tenant_id, return_id)
    if rec.status != ReturnStatus.PENDING.value:
        raise AppError(
            "RETURN_ALREADY_PROCESSED",
            status_code=409,
            detail=f"Return is already {rec.status}",
        )

    rec.status = ReturnStatus.REJECTED.value
    rec.rejection_reason = reason.strip()
    rec.approved_by_user_id = actor_user_id
    rec.approved_at = datetime.now(UTC)

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="RETURN_REJECTED",
        entity_type="return",
        entity_id=rec.id,
        reason=reason.strip(),
    )
    await db.commit()
    return _serialize(rec)
