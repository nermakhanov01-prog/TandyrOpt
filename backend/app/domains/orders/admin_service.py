from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.domains.audit.service import record_audit_event
from app.domains.auth.models import Role
from app.domains.customers.models import Customer, CustomerLocation
from app.domains.dispatch.models import Route
from app.domains.finance.service import lock_customer
from app.domains.orders.models import (
    Order,
    OrderPaymentStatus,
    OrderRevision,
    OrderSource,
    OrderStatus,
    OrderStatusHistory,
)
from app.domains.orders.schemas import (
    AdminOrderCreate,
    AdminOrderDetailResponse,
    AdminOrderResponse,
    AdminOrderUpdate,
    MissingShopResponse,
    OrderRevisionResponse,
    OrderStatusHistoryResponse,
    OrderTransitionRequest,
)
from app.domains.orders.service import (
    _build_item,
    _generate_order_number,
    apply_credit,
    check_order_credit,
    replace_order_items,
)
from app.domains.orders.state_machine import (
    CREDIT_APPROVER_ROLES,
    EDITABLE_BY_ADMIN_STATUSES,
    WORKFLOW_ONLY_STATUSES,
    compute_night_shift_dates,
    validate_transition,
)
from app.domains.pricing.service import evaluate_quote_lines, resolve_customer_pricing_context
from app.domains.products.schemas import quantize_money
from app.domains.tenants.models import TenantSettings


async def _enrich_orders(
    db: AsyncSession, tenant_id: uuid.UUID, orders: list[Order]
) -> list[AdminOrderResponse]:
    if not orders:
        return []
    cust_ids = {o.customer_id for o in orders}
    loc_ids = {o.customer_location_id for o in orders}

    customers = {
        c.id: c
        for c in (
            await db.execute(
                select(Customer).where(Customer.tenant_id == tenant_id, Customer.id.in_(cust_ids))
            )
        )
        .scalars()
        .all()
    }
    locations = {
        loc.id: loc
        for loc in (
            await db.execute(
                select(CustomerLocation).where(
                    CustomerLocation.tenant_id == tenant_id, CustomerLocation.id.in_(loc_ids)
                )
            )
        )
        .scalars()
        .all()
    }

    result: list[AdminOrderResponse] = []
    for o in orders:
        c = customers.get(o.customer_id)
        loc = locations.get(o.customer_location_id)
        resp = AdminOrderResponse.model_validate(o)
        resp.shop_name = c.shop_name if c else ""
        resp.contact_person = c.contact_person if c else ""
        resp.phone = c.phone if c else ""
        resp.location_label = loc.label if loc else None
        resp.location_address = loc.address if loc else None
        result.append(resp)
    return result


async def list_admin_orders(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    delivery_date: date | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    status: OrderStatus | None = None,
    customer_id: uuid.UUID | None = None,
    route_id: uuid.UUID | None = None,
    search: str | None = None,
    limit: int = 100,
) -> list[AdminOrderResponse]:
    stmt = (
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.tenant_id == tenant_id)
    )
    if delivery_date is not None:
        stmt = stmt.where(Order.delivery_date == delivery_date)
    if date_from is not None:
        stmt = stmt.where(Order.delivery_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(Order.delivery_date <= date_to)
    if status is not None:
        stmt = stmt.where(Order.status == status.value)
    if customer_id is not None:
        stmt = stmt.where(Order.customer_id == customer_id)
    if route_id is not None:
        stmt = stmt.where(Order.route_id == route_id)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.join(
            Customer,
            (Customer.tenant_id == Order.tenant_id) & (Customer.id == Order.customer_id),
        ).where(
            or_(
                Order.order_number.ilike(pattern),
                Customer.shop_name.ilike(pattern),
                Customer.phone.ilike(pattern),
            )
        )

    stmt = stmt.order_by(Order.delivery_date.desc(), Order.created_at.desc()).limit(
        min(max(limit, 1), 500)
    )
    rows = list((await db.execute(stmt)).scalars().all())
    return await _enrich_orders(db, tenant_id, rows)


async def get_admin_order_detail(
    db: AsyncSession, *, tenant_id: uuid.UUID, order_id: uuid.UUID
) -> AdminOrderDetailResponse:
    order = (
        await db.execute(
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.tenant_id == tenant_id, Order.id == order_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if order is None:
        raise AppError("ORDER_NOT_FOUND", status_code=404)

    enriched = (await _enrich_orders(db, tenant_id, [order]))[0]
    history = (
        await db.execute(
            select(OrderStatusHistory)
            .where(
                OrderStatusHistory.tenant_id == tenant_id,
                OrderStatusHistory.order_id == order_id,
            )
            .order_by(OrderStatusHistory.created_at.asc())
        )
    ).scalars().all()
    revisions = (
        await db.execute(
            select(OrderRevision)
            .where(OrderRevision.tenant_id == tenant_id, OrderRevision.order_id == order_id)
            .order_by(OrderRevision.revision_number.asc())
        )
    ).scalars().all()

    return AdminOrderDetailResponse(
        **enriched.model_dump(),
        status_history=[OrderStatusHistoryResponse.model_validate(h) for h in history],
        revisions=[OrderRevisionResponse.model_validate(r) for r in revisions],
    )


async def _lock_order(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> Order:
    customer_id = (
        await db.execute(select(Order.customer_id).where(Order.tenant_id == tenant_id, Order.id == order_id))
    ).scalar_one_or_none()
    if customer_id is None:
        raise AppError("ORDER_NOT_FOUND", status_code=404)
    await lock_customer(db, tenant_id=tenant_id, customer_id=customer_id)
    return (
        await db.execute(
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.tenant_id == tenant_id, Order.id == order_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


def _check_payment_method(ctx, method: str) -> None:
    allowed = set(ctx.customer.allowed_payment_methods or [])
    if method not in allowed:
        raise AppError("PAYMENT_METHOD_NOT_ALLOWED", status_code=422, extra={"allowed_payment_methods": sorted(allowed)})


async def create_admin_manual_order(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    payload: AdminOrderCreate,
    actor_user_id: uuid.UUID,
    actor_role: Role,
    request_id: str | None = None,
) -> AdminOrderDetailResponse:
    now = datetime.now(UTC)
    settings = (
        await db.execute(select(TenantSettings).where(TenantSettings.tenant_id == tenant_id))
    ).scalar_one_or_none()

    ctx = await resolve_customer_pricing_context(
        db, tenant_id=tenant_id, customer_id=payload.customer_id, at_time=now
    )
    await lock_customer(db, tenant_id=tenant_id, customer_id=payload.customer_id)
    _check_payment_method(ctx, payload.payment_method)
    loc = (
        await db.execute(
            select(CustomerLocation).where(
                CustomerLocation.tenant_id == tenant_id,
                CustomerLocation.customer_id == payload.customer_id,
                CustomerLocation.id == payload.customer_location_id,
                CustomerLocation.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if loc is None:
        raise AppError("LOCATION_NOT_FOUND", status_code=404)

    shift_dates = compute_night_shift_dates(settings, delivery_date=payload.delivery_date, now_utc=now)
    lines, subtotal, discount_amount, discount_rule, delivery_fee, _, total_amount = (
        evaluate_quote_lines(ctx, [(i.product_id, i.qty) for i in payload.items])
    )

    credit_check = await check_order_credit(
        db, tenant_id=tenant_id, customer_id=payload.customer_id, total=total_amount
    )
    credit_ok = credit_check.requires_approval and payload.credit_approved and actor_role in CREDIT_APPROVER_ROLES
    confirm_now = payload.auto_confirm and (not credit_check.requires_approval or credit_ok)
    initial_status = OrderStatus.CONFIRMED.value if confirm_now else OrderStatus.SUBMITTED.value
    order = Order(
        tenant_id=tenant_id,
        order_number=_generate_order_number(shift_dates.order_business_date),
        customer_id=payload.customer_id,
        customer_location_id=loc.id,
        route_id=loc.route_id or ctx.customer.default_route_id,
        status=initial_status,
        payment_status=OrderPaymentStatus.UNPAID.value,
        payment_method=payload.payment_method,
        order_business_date=shift_dates.order_business_date,
        production_date=shift_dates.production_date,
        delivery_date=payload.delivery_date,
        preferred_delivery_time=payload.preferred_delivery_time or loc.preferred_delivery_time,
        comment=payload.comment.strip() if payload.comment else None,
        pricing_version=ctx.pricing_version,
        subtotal_amount=subtotal,
        discount_amount=discount_amount,
        delivery_fee=delivery_fee,
        total_amount=total_amount,
        currency=ctx.currency,
        revision_number=1,
        is_post_cutoff_modified=shift_dates.is_post_cutoff_now,
        source=OrderSource.ADMIN_MANUAL.value,
        created_by_user_id=actor_user_id,
        submitted_at=now,
        confirmed_at=now if confirm_now else None,
        delivery_fee_rule_snapshot=ctx.delivery_fee_rule,
        free_delivery_threshold_snapshot=ctx.free_delivery_threshold,
        credit_approved_by_user_id=actor_user_id if credit_ok else None,
    )
    apply_credit(order, credit_check)
    db.add(order)
    await db.flush()

    snapshot_items = []
    for line in lines:
        db.add(_build_item(tenant_id, order.id, ctx, line))
        snapshot_items.append(line.model_dump(mode="json"))

    db.add(
        OrderStatusHistory(
            tenant_id=tenant_id,
            order_id=order.id,
            from_status=None,
            to_status=initial_status,
            changed_by_user_id=actor_user_id,
            actor_type="STAFF",
            reason="Manual order created by staff",
            created_at=now,
        )
    )
    db.add(
        OrderRevision(
            tenant_id=tenant_id,
            order_id=order.id,
            revision_number=1,
            is_post_cutoff=shift_dates.is_post_cutoff_now,
            changed_by_user_id=actor_user_id,
            reason="Manual admin creation",
            diff_payload={"created": True, "discount_rule": discount_rule},
            snapshot_payload={
                "delivery_date": order.delivery_date.isoformat(),
                "total_amount": f"{total_amount:.2f}",
                "items": snapshot_items,
            },
            created_at=now,
        )
    )
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role.value,
        action="order.created_manual",
        entity_type="order",
        entity_id=order.id,
        after_state={
            "order_number": order.order_number,
            "status": initial_status,
            "total_amount": f"{total_amount:.2f}",
            "is_post_cutoff": shift_dates.is_post_cutoff_now,
        },
        request_id=request_id,
    )
    await db.commit()
    return await get_admin_order_detail(db, tenant_id=tenant_id, order_id=order.id)


async def transition_admin_order(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    order_id: uuid.UUID,
    payload: OrderTransitionRequest,
    actor_user_id: uuid.UUID,
    actor_role: Role,
    request_id: str | None = None,
) -> AdminOrderDetailResponse:
    now = datetime.now(UTC)
    order = await _lock_order(db, tenant_id, order_id)

    credit_pending = order.requires_credit_approval and order.credit_approved_by_user_id is None
    role_for_check = actor_role
    if actor_role == Role.ACCOUNTANT and credit_pending and payload.to_status == OrderStatus.CONFIRMED:
        role_for_check = Role.ADMIN
    src, dst = validate_transition(
        order.status, payload.to_status, actor_role=role_for_check, reason=payload.reason
    )
    if dst in WORKFLOW_ONLY_STATUSES or (src == OrderStatus.DISPATCHED):
        raise AppError(
            "USE_DISPATCH_WORKFLOW",
            status_code=409,
            detail="Dispatch and delivery statuses change only through the dispatch workflow",
        )
    if dst == OrderStatus.CONFIRMED:
        if credit_pending and actor_role not in CREDIT_APPROVER_ROLES:
            raise AppError("CREDIT_APPROVAL_REQUIRED", status_code=403, detail=order.credit_warning)
        await check_order_credit(
            db, tenant_id=tenant_id, customer_id=order.customer_id, total=order.total_amount,
            exclude_order_id=order.id,
        )
        order.confirmed_at = now
        if credit_pending:
            order.credit_approved_by_user_id = actor_user_id
    order.status = dst.value
    order.updated_at = now
    if dst == OrderStatus.CANCELLED:
        order.cancellation_reason = payload.reason.strip() if payload.reason else None

    db.add(
        OrderStatusHistory(
            tenant_id=tenant_id,
            order_id=order.id,
            from_status=src.value,
            to_status=dst.value,
            changed_by_user_id=actor_user_id,
            actor_type="STAFF",
            reason=payload.reason.strip() if payload.reason else None,
            created_at=now,
        )
    )
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role.value,
        action=f"order.status_{dst.value.lower()}",
        entity_type="order",
        entity_id=order.id,
        before_state={"status": src.value},
        after_state={"status": dst.value, "reason": payload.reason},
        reason=payload.reason,
        request_id=request_id,
    )
    await db.commit()
    return await get_admin_order_detail(db, tenant_id=tenant_id, order_id=order.id)


async def edit_admin_order(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    order_id: uuid.UUID,
    payload: AdminOrderUpdate,
    actor_user_id: uuid.UUID,
    actor_role: Role,
    now_utc: datetime | None = None,
    request_id: str | None = None,
) -> AdminOrderDetailResponse:
    now = now_utc or datetime.now(UTC)
    settings = (
        await db.execute(select(TenantSettings).where(TenantSettings.tenant_id == tenant_id))
    ).scalar_one_or_none()

    order = await _lock_order(db, tenant_id, order_id)

    if order.status not in EDITABLE_BY_ADMIN_STATUSES:
        raise AppError("ORDER_NOT_EDITABLE", status_code=409)

    shift_dates = compute_night_shift_dates(settings, delivery_date=order.delivery_date, now_utc=now)
    is_post_cutoff = shift_dates.is_post_cutoff_now

    # Post-cutoff authorization & mandatory reason guard (Spec §14 & §15)
    if is_post_cutoff:
        allow_op = bool(settings.allow_operator_post_cutoff_edit) if settings else False
        if actor_role == Role.OPERATOR and not allow_op:
            raise AppError("POST_CUTOFF_EDIT_FORBIDDEN", status_code=403)
        if not payload.reason or len(payload.reason.strip()) < 3:
            raise AppError("REASON_REQUIRED", status_code=422)

    ctx = await resolve_customer_pricing_context(
        db, tenant_id=tenant_id, customer_id=order.customer_id, at_time=now
    )
    before_snapshot = {
        "delivery_date": order.delivery_date.isoformat(),
        "payment_method": order.payment_method,
        "total_amount": f"{quantize_money(order.total_amount):.2f}",
        "items": [
            {"product_id": str(i.product_id), "qty": str(i.ordered_qty), "line_total": str(i.line_total)}
            for i in order.items
        ],
    }

    if payload.customer_location_id is not None:
        loc = (
            await db.execute(
                select(CustomerLocation).where(
                    CustomerLocation.tenant_id == tenant_id,
                    CustomerLocation.customer_id == order.customer_id,
                    CustomerLocation.id == payload.customer_location_id,
                    CustomerLocation.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if loc is None:
            raise AppError("LOCATION_NOT_FOUND", status_code=404)
        order.customer_location_id = loc.id
        order.route_id = loc.route_id or ctx.customer.default_route_id

    if payload.route_id is not None:
        route = (
            await db.execute(select(Route.id).where(Route.tenant_id == tenant_id, Route.id == payload.route_id))
        ).scalar_one_or_none()
        if route is None:
            raise AppError("NOT_FOUND", status_code=404, detail="Route not found")
        order.route_id = route
    if payload.delivery_date is not None and payload.delivery_date != order.delivery_date:
        if order.status == OrderStatus.IN_PRODUCTION.value:
            raise AppError("ORDER_NOT_EDITABLE", status_code=409, detail="Cannot move an order in production")
        new_shift = compute_night_shift_dates(settings, delivery_date=payload.delivery_date, now_utc=now)
        if new_shift.is_post_cutoff_now and not is_post_cutoff:
            allow_op = bool(settings.allow_operator_post_cutoff_edit) if settings else False
            if actor_role == Role.OPERATOR and not allow_op:
                raise AppError("POST_CUTOFF_EDIT_FORBIDDEN", status_code=403)
            if not payload.reason or len(payload.reason.strip()) < 3:
                raise AppError("REASON_REQUIRED", status_code=422)
            is_post_cutoff = True
        order.delivery_date = payload.delivery_date
        order.production_date = new_shift.production_date
    if payload.payment_method is not None:
        _check_payment_method(ctx, payload.payment_method)
        order.payment_method = payload.payment_method
    if payload.preferred_delivery_time is not None:
        order.preferred_delivery_time = payload.preferred_delivery_time
    if payload.comment is not None:
        order.comment = payload.comment.strip()

    snapshot_items = before_snapshot["items"]
    if payload.items is not None:
        evaluated = evaluate_quote_lines(ctx, [(i.product_id, i.qty) for i in payload.items])
        credit_check = await check_order_credit(
            db, tenant_id=tenant_id, customer_id=order.customer_id, total=evaluated[-1], exclude_order_id=order.id
        )
        increased = evaluated[-1] > order.total_amount
        await replace_order_items(db, order, ctx, evaluated)
        apply_credit(order, credit_check)
        if credit_check.requires_approval and increased:
            if order.status == OrderStatus.SUBMITTED.value:
                order.credit_approved_by_user_id = None
            elif actor_role in CREDIT_APPROVER_ROLES:
                order.credit_approved_by_user_id = actor_user_id
            else:
                raise AppError("CREDIT_APPROVAL_REQUIRED", status_code=403, detail=order.credit_warning)
        snapshot_items = [line.model_dump(mode="json") for line in evaluated[0]]
    order.revision_number += 1
    if is_post_cutoff:
        order.is_post_cutoff_modified = True
    order.updated_at = now

    after_snapshot = {
        "delivery_date": order.delivery_date.isoformat(),
        "payment_method": order.payment_method,
        "total_amount": f"{quantize_money(order.total_amount):.2f}",
        "items": snapshot_items,
    }

    db.add(
        OrderRevision(
            tenant_id=tenant_id,
            order_id=order.id,
            revision_number=order.revision_number,
            is_post_cutoff=is_post_cutoff,
            changed_by_user_id=actor_user_id,
            reason=payload.reason.strip() if payload.reason else "Staff order edit",
            diff_payload={"before": before_snapshot, "after": after_snapshot},
            snapshot_payload=after_snapshot,
            created_at=now,
        )
    )
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role.value,
        action="order.edited_post_cutoff" if is_post_cutoff else "order.edited_staff",
        entity_type="order",
        entity_id=order.id,
        before_state=before_snapshot,
        after_state=after_snapshot,
        reason=payload.reason,
        request_id=request_id,
    )
    await db.commit()
    return await get_admin_order_detail(db, tenant_id=tenant_id, order_id=order.id)


async def list_missing_shops_for_date(
    db: AsyncSession, *, tenant_id: uuid.UUID, delivery_date: date
) -> list[MissingShopResponse]:
    """Returns active wholesale shops that have NO non-cancelled order for `delivery_date`."""
    ordered_cust_ids = set(
        (
            await db.execute(
                select(Order.customer_id).where(
                    Order.tenant_id == tenant_id,
                    Order.delivery_date == delivery_date,
                    Order.status != OrderStatus.CANCELLED.value,
                )
            )
        )
        .scalars()
        .all()
    )

    customers = (
        await db.execute(
            select(Customer)
            .where(
                Customer.tenant_id == tenant_id,
                Customer.is_active.is_(True),
                Customer.archived_at.is_(None),
            )
            .order_by(Customer.shop_name.asc())
        )
    ).scalars().all()

    last_order_rows = (
        await db.execute(
            select(Order.customer_id, func.max(Order.delivery_date))
            .where(Order.tenant_id == tenant_id, Order.status != OrderStatus.CANCELLED.value)
            .group_by(Order.customer_id)
        )
    ).all()
    last_by_cust = {row[0]: row[1] for row in last_order_rows}

    return [
        MissingShopResponse(
            customer_id=c.id,
            shop_name=c.shop_name,
            contact_person=c.contact_person,
            phone=c.phone,
            whatsapp=c.whatsapp,
            last_order_date=last_by_cust.get(c.id),
            delivery_date=delivery_date,
        )
        for c in customers
        if c.id not in ordered_cust_ids
    ]
