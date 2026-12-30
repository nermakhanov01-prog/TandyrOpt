from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.core.models import IdempotencyKey
from app.domains.audit.service import record_audit_event
from app.domains.customers.models import CustomerLocation
from app.domains.finance.ar_service import CreditCheckResult, evaluate_credit_control
from app.domains.finance.service import lock_customer
from app.domains.orders.models import (
    Order,
    OrderItem,
    OrderPaymentStatus,
    OrderRevision,
    OrderSource,
    OrderStatus,
    OrderStatusHistory,
)
from app.domains.orders.schemas import (
    CustomerCatalogCategory,
    CustomerCatalogProduct,
    CustomerCatalogResponse,
    CustomerOrderCreate,
    CustomerOrderUpdate,
    OrderResponse,
    PreviousOrderItemPreview,
    PreviousOrderResponse,
)
from app.domains.pricing.models import OrderQuote
from app.domains.pricing.service import (
    evaluate_quote_lines,
    resolve_customer_pricing_context,
)
from app.domains.products.models import ProductCategory, ProductUnit
from app.domains.products.schemas import quantize_money
from app.domains.tenants.models import TenantSettings

CUSTOMER_EDITABLE_STATUSES = {OrderStatus.DRAFT.value, OrderStatus.SUBMITTED.value}


def compute_delivery_schedule(
    settings: TenantSettings | None, now_utc: datetime | None = None
) -> tuple[date, date, list[date], str, time]:
    """Computes business date and earliest allowed delivery date in tenant timezone."""
    tz_name = settings.timezone if settings else "Asia/Almaty"
    tz = ZoneInfo(tz_name)
    cutoff = settings.order_cutoff_time if settings else time(21, 0, 0)
    lead_days = settings.cutoff_lead_days if settings else 1

    now_local = (now_utc or datetime.now(UTC)).astimezone(tz)
    business_date = now_local.date()

    # Before cutoff -> earliest delivery is today + lead_days; at/after cutoff -> today + lead_days + 1
    if now_local.time() < cutoff:
        earliest = business_date + timedelta(days=lead_days)
    else:
        earliest = business_date + timedelta(days=lead_days + 1)

    available = [earliest + timedelta(days=i) for i in range(7)]
    return business_date, earliest, available, tz_name, cutoff


def is_before_cutoff_for_delivery(
    settings: TenantSettings | None, delivery_date: date, now_utc: datetime | None = None
) -> bool:
    _, earliest, _, _, _ = compute_delivery_schedule(settings, now_utc=now_utc)
    return delivery_date >= earliest


OPEN_ORDER_STATUSES = (
    OrderStatus.SUBMITTED.value,
    OrderStatus.CONFIRMED.value,
    OrderStatus.IN_PRODUCTION.value,
    OrderStatus.READY.value,
    OrderStatus.DISPATCHED.value,
)
MAX_ORDER_HORIZON_DAYS = 30


def _build_item(tenant_id: uuid.UUID, order_id: uuid.UUID, ctx, line) -> OrderItem:
    prod = ctx.prices_by_product[line.product_id].product
    return OrderItem(
        tenant_id=tenant_id,
        order_id=order_id,
        product_id=line.product_id,
        product_sku_snapshot=line.sku,
        product_name_ru_snapshot=line.name_ru,
        product_name_kk_snapshot=line.name_kk,
        unit_snapshot=line.unit.value,
        ordered_qty=line.qty,
        unit_price=line.unit_price,
        discount_amount=quantize_money(max(line.base_price - line.unit_price, Decimal("0"))),
        line_total=line.line_total,
        price_source=line.price_source.value,
        cost_price_snapshot=quantize_money(prod.cost_price) if prod.cost_price is not None else None,
    )


async def check_order_credit(
    db: AsyncSession, *, tenant_id: uuid.UUID, customer_id: uuid.UUID, total: Decimal,
    exclude_order_id: uuid.UUID | None = None,
) -> CreditCheckResult:
    """Credit exposure includes other open orders that are not yet charged to the ledger."""
    stmt = select(func.coalesce(func.sum(Order.total_amount), 0)).where(
        Order.tenant_id == tenant_id,
        Order.customer_id == customer_id,
        Order.status.in_(OPEN_ORDER_STATUSES),
    )
    if exclude_order_id is not None:
        stmt = stmt.where(Order.id != exclude_order_id)
    pending = Decimal(str((await db.execute(stmt)).scalar_one()))
    credit_check = await evaluate_credit_control(
        db, tenant_id=tenant_id, customer_id=customer_id, order_total=total + pending
    )
    if not credit_check.allowed:
        raise AppError(
            "CREDIT_LIMIT_EXCEEDED",
            status_code=409,
            detail="; ".join(credit_check.violations),
            extra={
                "policy": credit_check.policy,
                "current_balance": str(credit_check.current_balance),
                "projected_balance": str(credit_check.projected_balance),
                "credit_limit": str(credit_check.credit_limit),
                "violations": credit_check.violations,
            },
        )
    return credit_check


def apply_credit(order: Order, credit_check: CreditCheckResult) -> None:
    order.requires_credit_approval = credit_check.requires_approval
    order.credit_warning = "; ".join(credit_check.violations) or None


async def replace_order_items(db: AsyncSession, order: Order, ctx, evaluated) -> None:
    lines, subtotal, discount_amount, _, delivery_fee, _, total_amount = evaluated
    for old_item in list(order.items):
        await db.delete(old_item)
    await db.flush()
    for line in lines:
        db.add(_build_item(order.tenant_id, order.id, ctx, line))
    order.pricing_version = ctx.pricing_version
    order.subtotal_amount = subtotal
    order.discount_amount = discount_amount
    order.delivery_fee = delivery_fee
    order.total_amount = total_amount
    order.delivery_fee_rule_snapshot = ctx.delivery_fee_rule
    order.free_delivery_threshold_snapshot = ctx.free_delivery_threshold


async def verify_quote(db: AsyncSession, *, tenant_id, customer_id, quote_id, ctx, evaluated, now) -> OrderQuote:
    lines, subtotal, discount_amount, _, delivery_fee, _, total_amount = evaluated
    quote_obj = (
        await db.execute(
            select(OrderQuote).where(
                OrderQuote.tenant_id == tenant_id,
                OrderQuote.customer_id == customer_id,
                OrderQuote.id == quote_id,
            )
        )
    ).scalar_one_or_none()
    if quote_obj is None:
        raise AppError("QUOTE_NOT_FOUND", status_code=404)
    if quote_obj.expires_at < now:
        raise AppError(
            "QUOTE_EXPIRED",
            status_code=409,
            extra={"fresh_pricing_version": ctx.pricing_version, "fresh_total_amount": f"{total_amount:.2f}"},
        )
    quoted = sorted((str(i["product_id"]), Decimal(str(i["qty"]))) for i in quote_obj.items_snapshot)
    actual = sorted((str(ln.product_id), Decimal(ln.qty)) for ln in lines)
    if (
        quote_obj.pricing_version != ctx.pricing_version
        or quantize_money(quote_obj.total_amount) != total_amount
        or quoted != actual
    ):
        raise AppError(
            "STALE_PRICE_QUOTE",
            status_code=409,
            extra={
                "quoted_pricing_version": quote_obj.pricing_version,
                "fresh_pricing_version": ctx.pricing_version,
                "quoted_total_amount": f"{quantize_money(quote_obj.total_amount):.2f}",
                "fresh_total_amount": f"{total_amount:.2f}",
                "fresh_subtotal_amount": f"{subtotal:.2f}",
                "fresh_discount_amount": f"{discount_amount:.2f}",
                "fresh_delivery_fee": f"{delivery_fee:.2f}",
            },
        )
    return quote_obj


async def reload_order(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> Order:
    return (
        await db.execute(
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.tenant_id == tenant_id, Order.id == order_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


def _generate_order_number(business_date: date) -> str:
    suffix = secrets.token_hex(3).upper()
    return f"HN-{business_date.strftime('%Y%m%d')}-{suffix}"


def _serialize_order(order: Order, settings: TenantSettings | None) -> OrderResponse:
    resp = OrderResponse.model_validate(order)
    resp.can_customer_edit = (
        order.status in CUSTOMER_EDITABLE_STATUSES
        and is_before_cutoff_for_delivery(settings, order.delivery_date)
    )
    return resp


async def get_customer_catalog(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
) -> CustomerCatalogResponse:
    settings = (
        await db.execute(select(TenantSettings).where(TenantSettings.tenant_id == tenant_id))
    ).scalar_one_or_none()
    _, earliest, available, tz_name, cutoff = compute_delivery_schedule(settings)

    ctx = await resolve_customer_pricing_context(
        db, tenant_id=tenant_id, customer_id=customer_id
    )
    categories = (
        await db.execute(
            select(ProductCategory)
            .where(ProductCategory.tenant_id == tenant_id, ProductCategory.is_active.is_(True))
            .order_by(ProductCategory.sort_order.asc(), ProductCategory.name_ru.asc())
        )
    ).scalars().all()

    products = [
        CustomerCatalogProduct(
            id=eff.product.id,
            category_id=eff.product.category_id,
            sku=eff.product.sku,
            name_ru=eff.product.name_ru,
            name_kk=eff.product.name_kk,
            description_ru=eff.product.description_ru,
            description_kk=eff.product.description_kk,
            image_url=eff.product.image_url,
            unit=ProductUnit(eff.product.unit),
            qty_precision=eff.product.qty_precision,
            base_price=quantize_money(eff.product.base_price),
            unit_price=eff.unit_price,
            price_source=eff.price_source,
            min_order_qty=eff.product.min_order_qty,
            qty_step=eff.product.qty_step,
            sort_order=eff.product.sort_order,
        )
        for eff in ctx.prices_by_product.values()
    ]

    return CustomerCatalogResponse(
        pricing_version=ctx.pricing_version,
        currency=ctx.currency,
        timezone=tz_name,
        order_cutoff_time=cutoff.strftime("%H:%M"),
        earliest_delivery_date=earliest,
        available_delivery_dates=available,
        delivery_fee=ctx.delivery_fee_rule,
        free_delivery_threshold=ctx.free_delivery_threshold,
        volume_discount_tiers=ctx.volume_discount_tiers,
        categories=[
            CustomerCatalogCategory(
                id=c.id,
                slug=c.slug,
                name_ru=c.name_ru,
                name_kk=c.name_kk,
                sort_order=c.sort_order,
            )
            for c in categories
        ],
        products=products,
    )


async def get_customer_previous_order(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
) -> PreviousOrderResponse:
    prev = (
        await db.execute(
            select(Order)
            .options(selectinload(Order.items))
            .where(
                Order.tenant_id == tenant_id,
                Order.customer_id == customer_id,
                Order.status != OrderStatus.CANCELLED.value,
            )
            .order_by(Order.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if prev is None:
        return PreviousOrderResponse(found=False)

    ctx = await resolve_customer_pricing_context(
        db, tenant_id=tenant_id, customer_id=customer_id
    )
    items_preview: list[PreviousOrderItemPreview] = []
    unavailable_count = 0
    price_changed_count = 0

    for item in prev.items:
        eff = ctx.prices_by_product.get(item.product_id)
        is_avail = eff is not None
        current_price = eff.unit_price if eff is not None else None
        prev_price = quantize_money(item.unit_price)
        changed = is_avail and current_price != prev_price
        if not is_avail:
            unavailable_count += 1
        if changed:
            price_changed_count += 1
        items_preview.append(
            PreviousOrderItemPreview(
                product_id=item.product_id,
                sku=item.product_sku_snapshot,
                name_ru=item.product_name_ru_snapshot,
                name_kk=item.product_name_kk_snapshot,
                qty=item.ordered_qty,
                previous_unit_price=prev_price,
                current_unit_price=current_price,
                is_available=is_avail,
                price_changed=changed,
            )
        )

    return PreviousOrderResponse(
        found=True,
        order_id=prev.id,
        order_number=prev.order_number,
        delivery_date=prev.delivery_date,
        customer_location_id=prev.customer_location_id,
        payment_method=prev.payment_method,
        items=items_preview,
        unavailable_count=unavailable_count,
        price_changed_count=price_changed_count,
    )


async def list_customer_orders(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    limit: int = 30,
) -> list[OrderResponse]:
    settings = (
        await db.execute(select(TenantSettings).where(TenantSettings.tenant_id == tenant_id))
    ).scalar_one_or_none()
    rows = (
        await db.execute(
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.tenant_id == tenant_id, Order.customer_id == customer_id)
            .order_by(Order.created_at.desc())
            .limit(min(max(limit, 1), 100))
        )
    ).scalars().all()
    return [_serialize_order(o, settings) for o in rows]


async def create_customer_order(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    payload: CustomerOrderCreate,
    idempotency_key: str | None = None,
    request_id: str | None = None,
) -> OrderResponse:
    now = datetime.now(UTC)
    endpoint_name = f"POST /v1/customer/orders/{customer_id}"
    order_idem = (
        hashlib.sha256(f"{customer_id}:{idempotency_key}".encode()).hexdigest() if idempotency_key else None
    )
    await lock_customer(db, tenant_id=tenant_id, customer_id=customer_id)
    req_hash = hashlib.sha256(
        json.dumps(payload.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    settings = (
        await db.execute(select(TenantSettings).where(TenantSettings.tenant_id == tenant_id))
    ).scalar_one_or_none()

    # 1. Idempotency check
    if idempotency_key:
        existing_idem = (
            await db.execute(
                select(IdempotencyKey).where(
                    IdempotencyKey.tenant_id == tenant_id,
                    IdempotencyKey.endpoint == endpoint_name,
                    IdempotencyKey.key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing_idem is not None:
            if existing_idem.request_hash != req_hash:
                raise AppError("IDEMPOTENCY_CONFLICT", status_code=409)
            existing_order = (
                await db.execute(
                    select(Order)
                    .options(selectinload(Order.items))
                    .where(
                        Order.tenant_id == tenant_id,
                        Order.customer_id == customer_id,
                        Order.idempotency_key == order_idem,
                    )
                )
            ).scalar_one_or_none()
            if existing_order is not None:
                return _serialize_order(existing_order, settings)

    # 2. Resolve customer, location, payment method, and cutoff
    ctx = await resolve_customer_pricing_context(
        db, tenant_id=tenant_id, customer_id=customer_id, at_time=now
    )

    location = (
        await db.execute(
            select(CustomerLocation).where(
                CustomerLocation.tenant_id == tenant_id,
                CustomerLocation.customer_id == customer_id,
                CustomerLocation.id == payload.customer_location_id,
                CustomerLocation.is_active.is_(True),
                CustomerLocation.archived_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if location is None:
        raise AppError("LOCATION_NOT_FOUND", status_code=404)

    allowed_methods = set(ctx.customer.allowed_payment_methods or [])
    if payload.payment_method not in allowed_methods:
        raise AppError(
            "PAYMENT_METHOD_NOT_ALLOWED",
            status_code=422,
            extra={"allowed_payment_methods": sorted(allowed_methods)},
        )

    business_date, earliest_delivery, _, _, _ = compute_delivery_schedule(settings, now_utc=now)
    if payload.delivery_date < earliest_delivery:
        raise AppError(
            "ORDER_CUTOFF_PASSED",
            status_code=422,
            extra={"earliest_delivery_date": earliest_delivery.isoformat()},
        )

    if payload.delivery_date > earliest_delivery + timedelta(days=MAX_ORDER_HORIZON_DAYS):
        raise AppError("DELIVERY_DATE_TOO_FAR", status_code=422)

    # 3. Server-side pricing evaluation
    evaluated = evaluate_quote_lines(ctx, [(i.product_id, i.qty) for i in payload.items])
    (
        lines,
        subtotal,
        discount_amount,
        discount_rule,
        delivery_fee,
        _,
        total_amount,
    ) = evaluated

    # 4. Quote verification (stale-price & expiry protection — FINANCIAL_RULES §2.5)
    if payload.quote_id is None:
        raise AppError("QUOTE_REQUIRED", status_code=422, detail="A price quote is required to submit an order")
    quote_obj = await verify_quote(
        db, tenant_id=tenant_id, customer_id=customer_id, quote_id=payload.quote_id,
        ctx=ctx, evaluated=evaluated, now=now,
    )
    credit_check = await check_order_credit(db, tenant_id=tenant_id, customer_id=customer_id, total=total_amount)

    # 5. Transactional creation of order + immutable item snapshots + history + revision
    production_date = payload.delivery_date - timedelta(days=1)
    order = Order(
        tenant_id=tenant_id,
        order_number=_generate_order_number(business_date),
        customer_id=customer_id,
        customer_location_id=location.id,
        route_id=location.route_id or ctx.customer.default_route_id,
        status=OrderStatus.SUBMITTED.value,
        payment_status=OrderPaymentStatus.UNPAID.value,
        payment_method=payload.payment_method,
        order_business_date=business_date,
        production_date=production_date,
        delivery_date=payload.delivery_date,
        preferred_delivery_time=payload.preferred_delivery_time or location.preferred_delivery_time,
        comment=payload.comment.strip() if payload.comment else None,
        pricing_version=ctx.pricing_version,
        quote_id=quote_obj.id if quote_obj else None,
        subtotal_amount=subtotal,
        discount_amount=discount_amount,
        delivery_fee=delivery_fee,
        total_amount=total_amount,
        currency=ctx.currency,
        revision_number=1,
        requires_credit_approval=credit_check.requires_approval,
        credit_warning="; ".join(credit_check.violations) or None,
        delivery_fee_rule_snapshot=ctx.delivery_fee_rule,
        free_delivery_threshold_snapshot=ctx.free_delivery_threshold,
        source=(
            payload.source.value
            if payload.source in (OrderSource.CUSTOMER_LINK, OrderSource.REPEAT_ORDER)
            else OrderSource.CUSTOMER_LINK.value
        ),
        idempotency_key=order_idem,
        submitted_at=now,
    )
    db.add(order)
    await db.flush()

    snapshot_items: list[dict] = []
    for line in lines:
        oi = _build_item(tenant_id, order.id, ctx, line)
        db.add(oi)
        snapshot_items.append(line.model_dump(mode="json"))

    quote_obj.consumed_by_order_id = order.id

    db.add(
        OrderStatusHistory(
            tenant_id=tenant_id,
            order_id=order.id,
            from_status=None,
            to_status=OrderStatus.SUBMITTED.value,
            actor_type="CUSTOMER",
            reason="Submitted via customer personal link",
            created_at=now,
        )
    )
    db.add(
        OrderRevision(
            tenant_id=tenant_id,
            order_id=order.id,
            revision_number=1,
            is_post_cutoff=False,
            reason="Initial order submission",
            diff_payload={"created": True, "discount_rule": discount_rule},
            snapshot_payload={
                "delivery_date": order.delivery_date.isoformat(),
                "payment_method": order.payment_method,
                "total_amount": f"{total_amount:.2f}",
                "items": snapshot_items,
            },
            created_at=now,
        )
    )

    if idempotency_key:
        db.add(
            IdempotencyKey(
                tenant_id=tenant_id,
                key=idempotency_key,
                endpoint=endpoint_name,
                request_hash=req_hash,
                response_status=201,
                response_body={"order_id": str(order.id), "order_number": order.order_number},
                expires_at=now + timedelta(hours=24),
            )
        )

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=None,
        actor_type="CUSTOMER",
        actor_role="CUSTOMER",
        action="order.submitted",
        entity_type="order",
        entity_id=order.id,
        after_state={
            "order_number": order.order_number,
            "customer_id": str(customer_id),
            "delivery_date": order.delivery_date.isoformat(),
            "total_amount": f"{total_amount:.2f}",
            "pricing_version": ctx.pricing_version,
        },
        request_id=request_id,
    )
    await db.commit()

    loaded = await reload_order(db, tenant_id, order.id)
    return _serialize_order(loaded, settings)


async def update_customer_order(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    order_id: uuid.UUID,
    payload: CustomerOrderUpdate,
    request_id: str | None = None,
) -> OrderResponse:
    now = datetime.now(UTC)
    await lock_customer(db, tenant_id=tenant_id, customer_id=customer_id)
    settings = (
        await db.execute(select(TenantSettings).where(TenantSettings.tenant_id == tenant_id))
    ).scalar_one_or_none()

    order = (
        await db.execute(
            select(Order)
            .options(selectinload(Order.items))
            .where(
                Order.tenant_id == tenant_id,
                Order.customer_id == customer_id,
                Order.id == order_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if order is None:
        raise AppError("ORDER_NOT_FOUND", status_code=404)

    if order.status not in CUSTOMER_EDITABLE_STATUSES:
        raise AppError("ORDER_NOT_EDITABLE", status_code=409)

    if not is_before_cutoff_for_delivery(settings, order.delivery_date, now_utc=now):
        raise AppError("ORDER_CUTOFF_PASSED", status_code=409)

    ctx = await resolve_customer_pricing_context(
        db, tenant_id=tenant_id, customer_id=customer_id, at_time=now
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
                    CustomerLocation.customer_id == customer_id,
                    CustomerLocation.id == payload.customer_location_id,
                    CustomerLocation.is_active.is_(True),
                    CustomerLocation.archived_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if loc is None:
            raise AppError("LOCATION_NOT_FOUND", status_code=404)
        order.customer_location_id = loc.id
        order.route_id = loc.route_id or ctx.customer.default_route_id

    if payload.delivery_date is not None:
        if not is_before_cutoff_for_delivery(settings, payload.delivery_date, now_utc=now):
            raise AppError("ORDER_CUTOFF_PASSED", status_code=422)
        _, earliest, _, _, _ = compute_delivery_schedule(settings, now_utc=now)
        if payload.delivery_date > earliest + timedelta(days=MAX_ORDER_HORIZON_DAYS):
            raise AppError("DELIVERY_DATE_TOO_FAR", status_code=422)
        order.delivery_date = payload.delivery_date
        order.production_date = payload.delivery_date - timedelta(days=1)

    if payload.payment_method is not None:
        allowed_methods = set(ctx.customer.allowed_payment_methods or [])
        if payload.payment_method not in allowed_methods:
            raise AppError("PAYMENT_METHOD_NOT_ALLOWED", status_code=422)
        order.payment_method = payload.payment_method

    if payload.preferred_delivery_time is not None:
        order.preferred_delivery_time = payload.preferred_delivery_time
    if payload.comment is not None:
        order.comment = payload.comment.strip()

    snapshot_items = before_snapshot["items"]
    if payload.items is not None:
        evaluated = evaluate_quote_lines(ctx, [(i.product_id, i.qty) for i in payload.items])
        if payload.quote_id is not None:
            quote_obj = await verify_quote(
                db, tenant_id=tenant_id, customer_id=customer_id, quote_id=payload.quote_id,
                ctx=ctx, evaluated=evaluated, now=now,
            )
            quote_obj.consumed_by_order_id = order.id
        credit_check = await check_order_credit(
            db, tenant_id=tenant_id, customer_id=customer_id, total=evaluated[-1], exclude_order_id=order.id
        )
        await replace_order_items(db, order, ctx, evaluated)
        apply_credit(order, credit_check)
        order.quote_id = payload.quote_id
        snapshot_items = [line.model_dump(mode="json") for line in evaluated[0]]
    order.revision_number += 1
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
            is_post_cutoff=False,
            reason="Customer pre-cutoff edit",
            diff_payload={"before": before_snapshot, "after": after_snapshot},
            snapshot_payload=after_snapshot,
            created_at=now,
        )
    )
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=None,
        actor_type="CUSTOMER",
        actor_role="CUSTOMER",
        action="order.updated_by_customer",
        entity_type="order",
        entity_id=order.id,
        before_state=before_snapshot,
        after_state=after_snapshot,
        request_id=request_id,
    )
    await db.commit()

    loaded = await reload_order(db, tenant_id, order.id)
    return _serialize_order(loaded, settings)
