from __future__ import annotations

import math
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.core.exports import build_pdf
from app.domains.audit.service import record_audit_event
from app.domains.orders.models import Order, OrderItem, OrderStatus, OrderStatusHistory
from app.domains.production.models import (
    InventoryMovement,
    InventoryMovementType,
    PlanItemStatus,
    ProductionBatch,
    ProductionPlan,
    ProductionPlanItem,
    ProductionPlanOrderLink,
    ProductionPlanStatus,
    ProductionShift,
)
from app.domains.production.schemas import (
    BatchCreateRequest,
    GeneratePlanRequest,
    InventoryAdjustmentRequest,
    InventoryStockResponse,
    ProductionBatchResponse,
    ProductionPlanItemResponse,
    ProductionPlanResponse,
    ShiftCreate,
    ShortageAllocationRequest,
)
from app.domains.products.models import Product, ProductUnit, ReserveType


async def _advisory(db: AsyncSession, key: str) -> None:
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": key})


async def _lock_plan(db: AsyncSession, tenant_id: uuid.UUID, plan_id: uuid.UUID) -> ProductionPlan:
    day = (
        await db.execute(
            select(ProductionPlan.delivery_date).where(ProductionPlan.tenant_id == tenant_id, ProductionPlan.id == plan_id)
        )
    ).scalar_one_or_none()
    if day is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Production plan not found")
    await _advisory(db, f"plan:{tenant_id}:{day}")
    return (
        await db.execute(
            select(ProductionPlan)
            .options(selectinload(ProductionPlan.items))
            .where(ProductionPlan.tenant_id == tenant_id, ProductionPlan.id == plan_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


async def _linked_order_ids(db: AsyncSession, plan: ProductionPlan) -> list[uuid.UUID]:
    return list(
        (
            await db.execute(
                select(ProductionPlanOrderLink.order_id).where(
                    ProductionPlanOrderLink.tenant_id == plan.tenant_id,
                    ProductionPlanOrderLink.plan_id == plan.id,
                    ProductionPlanOrderLink.is_active.is_(True),
                )
            )
        ).scalars()
    )


def _calc_reserve_qty(product: Product, ordered_qty: Decimal) -> Decimal:
    if product.default_reserve_value <= 0:
        return Decimal("0")
    if product.default_reserve_type == ReserveType.FIXED.value:
        raw = product.default_reserve_value
    else:
        raw = ordered_qty * product.default_reserve_value / Decimal("100")

    if product.unit in (ProductUnit.PIECE.value, ProductUnit.PACK.value):
        return Decimal(math.ceil(raw))
    quant = Decimal("1") if product.qty_precision == 0 else Decimal(f"1e-{product.qty_precision}")
    return raw.quantize(quant, rounding=ROUND_CEILING)


def _compute_item_status_and_deltas(
    ordered_qty: Decimal,
    planned_qty: Decimal,
    good_qty: Decimal,
) -> tuple[Decimal, Decimal, str]:
    shortage = max(Decimal("0"), ordered_qty - good_qty)
    surplus = max(Decimal("0"), good_qty - ordered_qty)
    if good_qty <= 0:
        st = PlanItemStatus.PENDING.value
    elif good_qty >= planned_qty:
        st = PlanItemStatus.DONE.value
    else:
        st = PlanItemStatus.IN_PROGRESS.value
    return shortage, surplus, st


async def _serialize_plan(db: AsyncSession, plan: ProductionPlan) -> ProductionPlanResponse:
    prod_ids = [i.product_id for i in plan.items]
    prods: dict[uuid.UUID, Product] = {}
    if prod_ids:
        rows = (
            await db.execute(
                select(Product).where(Product.tenant_id == plan.tenant_id, Product.id.in_(prod_ids))
            )
        ).scalars().all()
        prods = {p.id: p for p in rows}

    linked_ids = await _linked_order_ids(db, plan)

    batches = (
        await db.execute(
            select(ProductionBatch)
            .where(ProductionBatch.tenant_id == plan.tenant_id, ProductionBatch.plan_id == plan.id)
            .order_by(ProductionBatch.created_at.desc())
        )
    ).scalars().all()

    item_responses = []
    for item in plan.items:
        p = prods.get(item.product_id)
        item_responses.append(
            ProductionPlanItemResponse(
                id=item.id,
                product_id=item.product_id,
                product_sku=p.sku if p else "",
                product_name_ru=p.name_ru if p else "",
                product_name_kk=p.name_kk if p else "",
                unit=p.unit if p else "PIECE",
                ordered_qty=item.ordered_qty,
                reserve_qty=item.reserve_qty,
                planned_qty=item.planned_qty,
                produced_qty=item.produced_qty,
                defect_qty=item.defect_qty,
                good_qty=item.good_qty,
                shortage_qty=item.shortage_qty,
                surplus_qty=item.surplus_qty,
                status=item.status,
            )
        )

    return ProductionPlanResponse(
        id=plan.id,
        production_date=plan.production_date,
        delivery_date=plan.delivery_date,
        shift_id=plan.shift_id,
        status=plan.status,
        revision_number=plan.revision_number,
        parent_plan_id=plan.parent_plan_id,
        diff_summary_json=plan.diff_summary_json,
        notes=plan.notes,
        linked_order_count=len(linked_ids),
        linked_order_ids=linked_ids,
        completed_at=plan.completed_at,
        created_at=plan.created_at,
        items=item_responses,
        batches=[ProductionBatchResponse.model_validate(b) for b in batches],
    )


async def list_shifts(db: AsyncSession, tenant_id: uuid.UUID) -> list[ProductionShift]:
    return list(
        (
            await db.execute(
                select(ProductionShift)
                .where(ProductionShift.tenant_id == tenant_id)
                .order_by(ProductionShift.start_time.asc())
            )
        ).scalars().all()
    )


async def create_shift(
    db: AsyncSession, tenant_id: uuid.UUID, payload: ShiftCreate
) -> ProductionShift:
    shift = ProductionShift(
        tenant_id=tenant_id,
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
        start_time=payload.start_time,
        end_time=payload.end_time,
    )
    db.add(shift)
    await db.commit()
    await db.refresh(shift)
    return shift


async def generate_or_revise_plan(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    payload: GeneratePlanRequest,
) -> ProductionPlanResponse:
    await _advisory(db, f"plan:{tenant_id}:{payload.delivery_date}")
    if payload.shift_id is not None:
        shift = (
            await db.execute(
                select(ProductionShift.id).where(
                    ProductionShift.tenant_id == tenant_id, ProductionShift.id == payload.shift_id
                )
            )
        ).first()
        if shift is None:
            raise AppError("NOT_FOUND", status_code=404, detail="Shift not found")

    # 1. Load eligible orders for this delivery_date
    order_stmt = (
        select(Order)
        .options(selectinload(Order.items))
        .where(
            Order.tenant_id == tenant_id,
            Order.delivery_date == payload.delivery_date,
            Order.status.in_([OrderStatus.CONFIRMED.value, OrderStatus.IN_PRODUCTION.value]),
        )
    )
    if payload.shift_id is not None:
        order_stmt = order_stmt.where(
            (Order.shift_id == payload.shift_id) | (Order.shift_id.is_(None))
        )

    order_stmt = order_stmt.order_by(Order.id).with_for_update().execution_options(populate_existing=True)
    orders = list((await db.execute(order_stmt)).scalars().all())
    busy = set(
        (
            await db.execute(
                select(ProductionPlanOrderLink.order_id)
                .join(ProductionPlan, ProductionPlan.id == ProductionPlanOrderLink.plan_id)
                .where(
                    ProductionPlanOrderLink.tenant_id == tenant_id,
                    ProductionPlanOrderLink.is_active.is_(True),
                    ProductionPlan.delivery_date == payload.delivery_date,
                    ProductionPlan.shift_id.is_distinct_from(payload.shift_id),
                )
            )
        ).scalars()
    )
    orders = [o for o in orders if o.id not in busy]
    if not orders:
        raise AppError(
            "NO_ORDERS_FOR_PRODUCTION",
            status_code=422,
            detail="No confirmed orders found for this delivery date",
        )

    # 2. Check existing active plan for same delivery_date & shift_id
    prev_stmt = (
        select(ProductionPlan)
        .options(selectinload(ProductionPlan.items))
        .where(
            ProductionPlan.tenant_id == tenant_id,
            ProductionPlan.delivery_date == payload.delivery_date,
            ProductionPlan.status.in_(
                [ProductionPlanStatus.DRAFT.value, ProductionPlanStatus.IN_PROGRESS.value]
            ),
        )
        .order_by(ProductionPlan.revision_number.desc())
    )
    if payload.shift_id is None:
        prev_stmt = prev_stmt.where(ProductionPlan.shift_id.is_(None))
    else:
        prev_stmt = prev_stmt.where(ProductionPlan.shift_id == payload.shift_id)
    prev_plan = (await db.execute(prev_stmt)).scalars().first()

    prev_ordered_by_prod: dict[uuid.UUID, Decimal] = {}
    prev_produced_by_prod: dict[uuid.UUID, tuple[Decimal, Decimal, Decimal]] = {}
    revision_number = 1
    parent_plan_id = None

    if prev_plan is not None:
        revision_number = prev_plan.revision_number + 1
        parent_plan_id = prev_plan.id
        for pi in prev_plan.items:
            prev_ordered_by_prod[pi.product_id] = pi.ordered_qty
            prev_produced_by_prod[pi.product_id] = (pi.produced_qty, pi.defect_qty, pi.good_qty)
        prev_plan.status = ProductionPlanStatus.SUPERSEDED.value
        # Deactivate old active order links so partial unique index allows relinking into new revision
        old_links = (
            await db.execute(
                select(ProductionPlanOrderLink).where(
                    ProductionPlanOrderLink.tenant_id == tenant_id,
                    ProductionPlanOrderLink.plan_id == prev_plan.id,
                    ProductionPlanOrderLink.is_active.is_(True),
                )
            )
        ).scalars().all()
        for lnk in old_links:
            lnk.is_active = False
        await db.flush()

    # 3. Aggregate quantities by product
    agg_qty: dict[uuid.UUID, Decimal] = defaultdict(lambda: Decimal("0"))
    for o in orders:
        for item in o.items:
            agg_qty[item.product_id] += item.ordered_qty

    prods = (
        await db.execute(
            select(Product).where(
                Product.tenant_id == tenant_id, Product.id.in_(list(agg_qty.keys()))
            )
        )
    ).scalars().all()
    prod_map = {p.id: p for p in prods}

    # Build visible diff summary vs previous revision
    diff_changes: list[dict] = []
    if prev_plan is not None:
        all_pids = set(agg_qty.keys()) | set(prev_ordered_by_prod.keys())
        for pid in all_pids:
            old_q = prev_ordered_by_prod.get(pid, Decimal("0"))
            new_q = agg_qty.get(pid, Decimal("0"))
            if old_q != new_q:
                p = prod_map.get(pid)
                diff_changes.append(
                    {
                        "product_id": str(pid),
                        "sku": p.sku if p else str(pid),
                        "old_ordered_qty": str(old_q),
                        "new_ordered_qty": str(new_q),
                        "delta": str(new_q - old_q),
                    }
                )

    plan = ProductionPlan(
        tenant_id=tenant_id,
        production_date=payload.delivery_date - timedelta(days=1),
        delivery_date=payload.delivery_date,
        shift_id=payload.shift_id,
        status=ProductionPlanStatus.IN_PROGRESS.value,
        revision_number=revision_number,
        parent_plan_id=parent_plan_id,
        diff_summary_json={"changes": diff_changes} if diff_changes else None,
        notes=payload.notes,
        created_by_user_id=actor_user_id,
    )
    db.add(plan)
    await db.flush()

    for pid, ordered_qty in agg_qty.items():
        product = prod_map[pid]
        reserve_qty = _calc_reserve_qty(product, ordered_qty)
        planned_qty = ordered_qty + reserve_qty
        prod_q, def_q, good_q = prev_produced_by_prod.get(
            pid, (Decimal("0"), Decimal("0"), Decimal("0"))
        )
        shortage_q, surplus_q, st = _compute_item_status_and_deltas(
            ordered_qty, planned_qty, good_q
        )
        db.add(
            ProductionPlanItem(
                tenant_id=tenant_id,
                plan_id=plan.id,
                product_id=pid,
                ordered_qty=ordered_qty,
                reserve_qty=reserve_qty,
                planned_qty=planned_qty,
                produced_qty=prod_q,
                defect_qty=def_q,
                good_qty=good_q,
                shortage_qty=shortage_q,
                surplus_qty=surplus_q,
                status=st,
            )
        )

    # Link orders (partial unique index prevents double-inclusion across active plans)
    for o in orders:
        db.add(
            ProductionPlanOrderLink(
                tenant_id=tenant_id,
                plan_id=plan.id,
                order_id=o.id,
                order_revision_snapshot=o.revision_number,
                is_active=True,
            )
        )
        if payload.shift_id is not None:
            o.shift_id = payload.shift_id
        if o.status == OrderStatus.CONFIRMED.value:
            o.status = OrderStatus.IN_PRODUCTION.value
            db.add(
                OrderStatusHistory(
                    tenant_id=tenant_id,
                    order_id=o.id,
                    from_status=OrderStatus.CONFIRMED.value,
                    to_status=OrderStatus.IN_PRODUCTION.value,
                    changed_by_user_id=actor_user_id,
                    actor_type="STAFF",
                    reason=f"Added to production plan rev {revision_number}",
                )
            )

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="PRODUCTION_PLAN_GENERATED",
        entity_type="production_plan",
        entity_id=plan.id,
        after_state={
            "delivery_date": payload.delivery_date.isoformat(),
            "revision_number": revision_number,
            "order_count": len(orders),
            "diff": diff_changes,
        },
    )
    await db.commit()
    loaded = (
        await db.execute(
            select(ProductionPlan)
            .options(selectinload(ProductionPlan.items))
            .where(ProductionPlan.id == plan.id)
        )
    ).scalar_one()
    return await _serialize_plan(db, loaded)


async def list_plans(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    delivery_date: date | None = None,
    include_superseded: bool = False,
) -> list[ProductionPlanResponse]:
    stmt = (
        select(ProductionPlan)
        .options(selectinload(ProductionPlan.items))
        .where(ProductionPlan.tenant_id == tenant_id)
    )
    if delivery_date is not None:
        stmt = stmt.where(ProductionPlan.delivery_date == delivery_date)
    if not include_superseded:
        stmt = stmt.where(ProductionPlan.status != ProductionPlanStatus.SUPERSEDED.value)
    stmt = stmt.order_by(
        ProductionPlan.delivery_date.desc(), ProductionPlan.revision_number.desc()
    ).limit(60)
    plans = list((await db.execute(stmt)).scalars().all())
    return [await _serialize_plan(db, p) for p in plans]


async def get_plan(
    db: AsyncSession, *, tenant_id: uuid.UUID, plan_id: uuid.UUID
) -> ProductionPlanResponse:
    plan = (
        await db.execute(
            select(ProductionPlan)
            .options(selectinload(ProductionPlan.items))
            .where(ProductionPlan.tenant_id == tenant_id, ProductionPlan.id == plan_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if plan is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Production plan not found")
    return await _serialize_plan(db, plan)


async def record_batch(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    plan_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    payload: BatchCreateRequest,
) -> ProductionPlanResponse:
    if payload.defect_qty > payload.produced_qty:
        raise AppError(
            "VALIDATION_ERROR",
            status_code=422,
            detail="defect_qty cannot exceed produced_qty",
        )

    plan = await _lock_plan(db, tenant_id, plan_id)
    if plan.status in (ProductionPlanStatus.COMPLETED.value, ProductionPlanStatus.SUPERSEDED.value):
        raise AppError(
            "PLAN_NOT_EDITABLE",
            status_code=409,
            detail="Cannot record batches on a completed or superseded production plan",
        )

    plan_item = next((i for i in plan.items if i.product_id == payload.product_id), None)
    if plan_item is None:
        raise AppError(
            "PRODUCT_NOT_IN_PLAN",
            status_code=422,
            detail="Product is not part of this production plan",
        )

    batch = ProductionBatch(
        tenant_id=tenant_id,
        plan_id=plan.id,
        product_id=payload.product_id,
        produced_qty=payload.produced_qty,
        defect_qty=payload.defect_qty,
        defect_reason=payload.defect_reason,
        entered_by_user_id=actor_user_id,
    )
    db.add(batch)
    await db.flush()
    await db.refresh(batch)

    good_delta = payload.produced_qty - payload.defect_qty
    plan_item.produced_qty += payload.produced_qty
    plan_item.defect_qty += payload.defect_qty
    plan_item.good_qty += good_delta
    shortage_q, surplus_q, st = _compute_item_status_and_deltas(
        plan_item.ordered_qty, plan_item.planned_qty, plan_item.good_qty
    )
    plan_item.shortage_qty = shortage_q
    plan_item.surplus_qty = surplus_q
    plan_item.status = st

    if good_delta > 0:
        await _advisory(db, f"stock:{tenant_id}:{plan.delivery_date}")
        db.add(
            InventoryMovement(
                tenant_id=tenant_id,
                product_id=payload.product_id,
                delivery_date=plan.delivery_date,
                movement_type=InventoryMovementType.PRODUCTION_OUTPUT.value,
                qty_delta=good_delta,
                reference_type="production_batch",
                reference_id=batch.id,
                reason="Baker batch output",
                created_by_user_id=actor_user_id,
            )
        )

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="PRODUCTION_BATCH_RECORDED",
        entity_type="production_batch",
        entity_id=batch.id,
        after_state={
            "plan_id": str(plan.id),
            "product_id": str(payload.product_id),
            "produced_qty": str(payload.produced_qty),
            "defect_qty": str(payload.defect_qty),
            "good_qty": str(good_delta),
        },
    )
    await db.commit()
    return await get_plan(db, tenant_id=tenant_id, plan_id=plan.id)


async def allocate_shortage(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    plan_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    payload: ShortageAllocationRequest,
) -> ProductionPlanResponse:
    plan = await _lock_plan(db, tenant_id, plan_id)

    if plan.status != ProductionPlanStatus.IN_PROGRESS.value:
        raise AppError("PLAN_NOT_EDITABLE", status_code=409, detail="Plan is not IN_PROGRESS")
    plan_item = next((i for i in plan.items if i.product_id == payload.product_id), None)
    if plan_item is None:
        raise AppError("PRODUCT_NOT_IN_PLAN", status_code=422, detail="Product not in plan")

    linked_order_ids = set(await _linked_order_ids(db, plan))
    active_orders = list(
        (
            await db.execute(
                select(Order.id)
                .where(
                    Order.tenant_id == tenant_id,
                    Order.id.in_(linked_order_ids),
                    Order.status == OrderStatus.IN_PRODUCTION.value,
                )
                .order_by(Order.id)
                .with_for_update()
            )
        ).scalars()
    )
    items = {
        oi.id: oi
        for oi in (
            await db.execute(
                select(OrderItem)
                .where(
                    OrderItem.tenant_id == tenant_id,
                    OrderItem.order_id.in_(active_orders),
                    OrderItem.product_id == payload.product_id,
                )
                .execution_options(populate_existing=True)
            )
        ).scalars()
    }
    requested: dict[uuid.UUID, Decimal] = {}
    for line in payload.allocations:
        if line.order_id not in linked_order_ids:
            raise AppError("ORDER_NOT_IN_PLAN", status_code=422, detail="Order is not linked to this production plan")
        oi = items.get(line.order_item_id)
        if oi is None or oi.order_id != line.order_id:
            raise AppError("NOT_FOUND", status_code=404, detail="Order item not found")
        if oi.id in requested:
            raise AppError("VALIDATION_ERROR", status_code=422, detail="Duplicate order item")
        if line.allocated_qty > oi.ordered_qty:
            raise AppError(
                "ALLOCATION_EXCEEDS_ORDERED",
                status_code=422,
                detail="Allocated quantity cannot exceed ordered quantity",
            )
        requested[oi.id] = line.allocated_qty

    total_alloc = sum(
        (requested.get(oi.id, oi.allocated_qty if oi.allocated_qty is not None else oi.ordered_qty)
         for oi in items.values()),
        Decimal("0"),
    )
    if total_alloc > plan_item.good_qty:
        raise AppError(
            "ALLOCATION_EXCEEDS_PRODUCED",
            status_code=422,
            detail="Total allocated quantity exceeds good produced quantity",
            extra={"good_qty": str(plan_item.good_qty), "requested": str(total_alloc)},
        )
    for item_id, qty in requested.items():
        items[item_id].allocated_qty = qty

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="SHORTAGE_ALLOCATED",
        entity_type="production_plan",
        entity_id=plan.id,
        reason=payload.reason,
        after_state={
            "product_id": str(payload.product_id),
            "allocations": [
                {"order_id": str(a.order_id), "allocated_qty": str(a.allocated_qty)}
                for a in payload.allocations
            ],
        },
    )
    await db.commit()
    return await get_plan(db, tenant_id=tenant_id, plan_id=plan.id)


async def _auto_allocate_shortages(db: AsyncSession, plan: ProductionPlan, orders: list[Order]) -> None:
    """Proportionally distribute remaining shortages so READY orders fit produced stock."""
    by_prod: dict[uuid.UUID, list[OrderItem]] = defaultdict(list)
    for o in orders:
        for it in o.items:
            by_prod[it.product_id].append(it)
    for pi in plan.items:
        items = by_prod.get(pi.product_id, [])
        current = [it.allocated_qty if it.allocated_qty is not None else it.ordered_qty for it in items]
        total = sum(current, Decimal("0"))
        if total <= pi.good_qty:
            continue
        product = (
            await db.execute(select(Product).where(Product.tenant_id == plan.tenant_id, Product.id == pi.product_id))
        ).scalar_one()
        step = Decimal(1).scaleb(-product.qty_precision)
        remaining = pi.good_qty
        for it, cur in zip(items, current, strict=True):
            share = (cur * pi.good_qty / total).quantize(step, rounding=ROUND_FLOOR)
            it.allocated_qty = share
            remaining -= share
        for it in items:
            if remaining <= 0:
                break
            extra = min(remaining, it.ordered_qty - it.allocated_qty)
            it.allocated_qty += extra
            remaining -= extra


async def complete_plan(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    plan_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
) -> ProductionPlanResponse:
    plan = await _lock_plan(db, tenant_id, plan_id)
    if plan.status != ProductionPlanStatus.IN_PROGRESS.value:
        raise AppError("INVALID_STATE", status_code=409, detail="Plan is not IN_PROGRESS")

    plan.status = ProductionPlanStatus.COMPLETED.value
    plan.completed_at = datetime.now(UTC)

    links = await _linked_order_ids(db, plan)
    if links:
        orders = (
            await db.execute(
                select(Order)
                .options(selectinload(Order.items))
                .where(
                    Order.tenant_id == tenant_id,
                    Order.id.in_(links),
                    Order.status == OrderStatus.IN_PRODUCTION.value,
                )
                .order_by(Order.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalars().all()
        await _auto_allocate_shortages(db, plan, list(orders))
        for o in orders:
            o.status = OrderStatus.READY.value
            db.add(
                OrderStatusHistory(
                    tenant_id=tenant_id,
                    order_id=o.id,
                    from_status=OrderStatus.IN_PRODUCTION.value,
                    to_status=OrderStatus.READY.value,
                    changed_by_user_id=actor_user_id,
                    actor_type="STAFF",
                    reason=f"Production plan rev {plan.revision_number} completed",
                )
            )

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="PRODUCTION_PLAN_COMPLETED",
        entity_type="production_plan",
        entity_id=plan.id,
    )
    await db.commit()
    return await get_plan(db, tenant_id=tenant_id, plan_id=plan.id)


async def get_available_stock(
    db: AsyncSession, *, tenant_id: uuid.UUID, delivery_date: date
) -> list[InventoryStockResponse]:
    rows = (
        await db.execute(
            select(
                InventoryMovement.product_id,
                func.coalesce(func.sum(InventoryMovement.qty_delta), 0).label("avail"),
            )
            .where(
                InventoryMovement.tenant_id == tenant_id,
                InventoryMovement.delivery_date == delivery_date,
            )
            .group_by(InventoryMovement.product_id)
        )
    ).all()
    if not rows:
        return []
    pids = [r[0] for r in rows]
    prods = {
        p.id: p
        for p in (
            await db.execute(
                select(Product).where(Product.tenant_id == tenant_id, Product.id.in_(pids))
            )
        ).scalars().all()
    }
    return [
        InventoryStockResponse(
            product_id=pid,
            product_sku=prods[pid].sku if pid in prods else "",
            product_name_ru=prods[pid].name_ru if pid in prods else "",
            delivery_date=delivery_date,
            available_qty=Decimal(str(avail)),
        )
        for pid, avail in rows
    ]


async def create_inventory_adjustment(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    payload: InventoryAdjustmentRequest,
) -> InventoryMovement:
    if payload.movement_type not in (
        InventoryMovementType.MANUAL_ADJUSTMENT.value,
        InventoryMovementType.WRITEOFF.value,
    ):
        raise AppError("VALIDATION_ERROR", status_code=422, detail="Invalid adjustment type")
    delta = payload.qty_delta
    if delta == 0:
        raise AppError("VALIDATION_ERROR", status_code=422, detail="qty_delta cannot be zero")
    if payload.movement_type == InventoryMovementType.WRITEOFF.value:
        delta = -abs(delta)
    product = (
        await db.execute(select(Product.id).where(Product.tenant_id == tenant_id, Product.id == payload.product_id))
    ).first()
    if product is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Product not found")
    await _advisory(db, f"stock:{tenant_id}:{payload.delivery_date}")
    available = Decimal(
        str(
            (
                await db.execute(
                    select(func.coalesce(func.sum(InventoryMovement.qty_delta), 0)).where(
                        InventoryMovement.tenant_id == tenant_id,
                        InventoryMovement.delivery_date == payload.delivery_date,
                        InventoryMovement.product_id == payload.product_id,
                    )
                )
            ).scalar_one()
        )
    )
    if available + delta < 0:
        raise AppError("INSUFFICIENT_STOCK", status_code=422, detail="Adjustment would make stock negative",
                       extra={"available": str(available)})
    mv = InventoryMovement(
        tenant_id=tenant_id,
        product_id=payload.product_id,
        delivery_date=payload.delivery_date,
        movement_type=payload.movement_type,
        qty_delta=delta,
        reference_type="manual_adjustment",
        reason=payload.reason,
        created_by_user_id=actor_user_id,
    )
    db.add(mv)
    await db.flush()
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="INVENTORY_ADJUSTED",
        entity_type="inventory_movement",
        entity_id=mv.id,
        reason=payload.reason,
        after_state={"product_id": str(payload.product_id), "qty_delta": str(delta)},
    )
    await db.commit()
    await db.refresh(mv)
    return mv


def export_production_sheet_pdf(plan: ProductionPlanResponse) -> bytes:
    rows = [
        [it.product_sku, it.product_name_ru, it.unit, it.ordered_qty, it.reserve_qty, it.planned_qty,
         it.good_qty, it.defect_qty, it.shortage_qty]
        for it in plan.items
    ]
    return build_pdf(
        f"Production sheet — {plan.delivery_date.isoformat()} (rev {plan.revision_number})",
        ["SKU", "Product", "Unit", "Ordered", "Reserve", "Planned", "Good", "Defect", "Shortage"],
        rows,
        subtitle=f"Status: {plan.status} | Orders: {plan.linked_order_count}",
        wide=True,
    )
