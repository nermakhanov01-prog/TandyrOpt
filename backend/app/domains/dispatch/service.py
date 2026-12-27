from __future__ import annotations

import io
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.domains.audit.service import record_audit_event
from app.domains.customers.models import Customer, CustomerLocation
from app.domains.dispatch.models import (
    Delivery,
    DeliveryItem,
    DeliveryStatus,
    Dispatch,
    DispatchItem,
    DispatchStatus,
    Driver,
    Route,
    RouteStop,
    Vehicle,
)
from app.domains.dispatch.schemas import (
    DeliveryConfirmRequest,
    DeliveryItemResponse,
    DeliveryResponse,
    DispatchCreate,
    DispatchOrderSummary,
    DispatchResponse,
    DriverCreate,
    RouteCreate,
    VehicleCreate,
)
from app.domains.orders.models import Order, OrderStatus, OrderStatusHistory
from app.domains.production.models import InventoryMovement, InventoryMovementType


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


async def list_vehicles(db: AsyncSession, tenant_id: uuid.UUID) -> list[Vehicle]:
    return list(
        (
            await db.execute(
                select(Vehicle)
                .where(Vehicle.tenant_id == tenant_id)
                .order_by(Vehicle.plate_number.asc())
            )
        ).scalars().all()
    )


async def create_vehicle(
    db: AsyncSession, tenant_id: uuid.UUID, payload: VehicleCreate
) -> Vehicle:
    v = Vehicle(
        tenant_id=tenant_id,
        plate_number=payload.plate_number.strip().upper(),
        model=payload.model.strip(),
        capacity_kg=payload.capacity_kg,
    )
    db.add(v)
    await db.commit()
    await db.refresh(v)
    return v


async def list_drivers(db: AsyncSession, tenant_id: uuid.UUID) -> list[Driver]:
    return list(
        (
            await db.execute(
                select(Driver)
                .where(Driver.tenant_id == tenant_id)
                .order_by(Driver.full_name.asc())
            )
        ).scalars().all()
    )


async def create_driver(
    db: AsyncSession, tenant_id: uuid.UUID, payload: DriverCreate
) -> Driver:
    d = Driver(
        tenant_id=tenant_id,
        user_id=payload.user_id,
        full_name=payload.full_name.strip(),
        phone=payload.phone.strip(),
        vehicle_id=payload.vehicle_id,
    )
    db.add(d)
    await db.commit()
    await db.refresh(d)
    return d


async def list_routes(db: AsyncSession, tenant_id: uuid.UUID) -> list[Route]:
    return list(
        (
            await db.execute(
                select(Route)
                .options(selectinload(Route.stops))
                .where(Route.tenant_id == tenant_id)
                .order_by(Route.code.asc())
            )
        ).scalars().all()
    )


async def create_route(
    db: AsyncSession, tenant_id: uuid.UUID, payload: RouteCreate
) -> Route:
    r = Route(
        tenant_id=tenant_id,
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
        default_driver_id=payload.default_driver_id,
        default_vehicle_id=payload.default_vehicle_id,
    )
    db.add(r)
    await db.flush()
    for st in payload.stops:
        db.add(
            RouteStop(
                tenant_id=tenant_id,
                route_id=r.id,
                customer_location_id=st.customer_location_id,
                stop_order=st.stop_order,
            )
        )
    await db.commit()
    return (
        await db.execute(
            select(Route).options(selectinload(Route.stops)).where(Route.id == r.id)
        )
    ).scalar_one()


async def _serialize_dispatch(db: AsyncSession, disp: Dispatch) -> DispatchResponse:
    driver = (
        await db.execute(
            select(Driver).where(Driver.tenant_id == disp.tenant_id, Driver.id == disp.driver_id)
        )
    ).scalar_one()

    order_ids = [di.order_id for di in disp.items]
    orders_map: dict[uuid.UUID, Order] = {}
    cust_map: dict[uuid.UUID, Customer] = {}
    loc_map: dict[uuid.UUID, CustomerLocation] = {}
    deliv_map: dict[uuid.UUID, Delivery] = {}

    if order_ids:
        orders = (
            await db.execute(
                select(Order)
                .options(selectinload(Order.items))
                .where(Order.tenant_id == disp.tenant_id, Order.id.in_(order_ids))
            )
        ).scalars().all()
        orders_map = {o.id: o for o in orders}
        cids = list({o.customer_id for o in orders})
        lids = list({o.customer_location_id for o in orders})
        cust_map = {
            c.id: c
            for c in (
                await db.execute(
                    select(Customer).where(Customer.tenant_id == disp.tenant_id, Customer.id.in_(cids))
                )
            ).scalars().all()
        }
        loc_map = {
            loc.id: loc
            for loc in (
                await db.execute(
                    select(CustomerLocation).where(
                        CustomerLocation.tenant_id == disp.tenant_id,
                        CustomerLocation.id.in_(lids),
                    )
                )
            ).scalars().all()
        }
        deliv_map = {
            d.order_id: d
            for d in (
                await db.execute(
                    select(Delivery).where(
                        Delivery.tenant_id == disp.tenant_id, Delivery.order_id.in_(order_ids)
                    )
                )
            ).scalars().all()
        }

    order_summaries = []
    for di in sorted(disp.items, key=lambda x: x.stop_order):
        o = orders_map.get(di.order_id)
        if not o:
            continue
        c = cust_map.get(o.customer_id)
        loc = loc_map.get(o.customer_location_id)
        dlv = deliv_map.get(o.id)
        order_summaries.append(
            DispatchOrderSummary(
                dispatch_item_id=di.id,
                order_id=o.id,
                order_number=o.order_number,
                stop_order=di.stop_order,
                order_status=o.status,
                customer_id=o.customer_id,
                shop_name=c.shop_name if c else "",
                phone=c.phone if c else "",
                address=loc.address if loc else "",
                total_amount=o.total_amount,
                delivery_id=dlv.id if dlv else None,
                delivery_status=dlv.status if dlv else None,
                items=[
                    {
                        "order_item_id": str(it.id),
                        "product_id": str(it.product_id),
                        "sku": it.product_sku_snapshot,
                        "name_ru": it.product_name_ru_snapshot,
                        "ordered_qty": str(it.ordered_qty),
                        "allocated_qty": str(it.allocated_qty) if it.allocated_qty is not None else None,
                        "unit_price": str(it.unit_price),
                    }
                    for it in o.items
                ],
            )
        )

    return DispatchResponse(
        id=disp.id,
        dispatch_number=disp.dispatch_number,
        delivery_date=disp.delivery_date,
        route_id=disp.route_id,
        driver_id=disp.driver_id,
        driver_name=driver.full_name,
        vehicle_id=disp.vehicle_id,
        status=disp.status,
        loaded_at=disp.loaded_at,
        completed_at=disp.completed_at,
        orders=order_summaries,
    )


async def create_dispatch(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    payload: DispatchCreate,
) -> DispatchResponse:
    driver = (
        await db.execute(
            select(Driver).where(Driver.tenant_id == tenant_id, Driver.id == payload.driver_id)
        )
    ).scalar_one_or_none()
    if driver is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Driver not found")

    unique_order_ids = list(dict.fromkeys(payload.order_ids))
    orders = list(
        (
            await db.execute(
                select(Order)
                .options(selectinload(Order.items))
                .where(Order.tenant_id == tenant_id, Order.id.in_(unique_order_ids))
                .with_for_update()
            )
        ).scalars().all()
    )
    if len(orders) != len(unique_order_ids):
        raise AppError("NOT_FOUND", status_code=404, detail="One or more orders not found")

    # Anti-double-dispatch check
    existing_links = (
        await db.execute(
            select(DispatchItem).where(
                DispatchItem.tenant_id == tenant_id,
                DispatchItem.order_id.in_(unique_order_ids),
            )
        )
    ).scalars().all()
    if existing_links:
        raise AppError(
            "ORDER_ALREADY_DISPATCHED",
            status_code=409,
            detail="One or more orders are already assigned to a dispatch",
        )

    # Check stock availability against inventory_movements (block over-dispatch!)
    required_by_prod: dict[uuid.UUID, Decimal] = defaultdict(lambda: Decimal("0"))
    for o in orders:
        if o.status not in (OrderStatus.READY.value, OrderStatus.CONFIRMED.value):
            raise AppError(
                "INVALID_ORDER_STATUS_FOR_DISPATCH",
                status_code=422,
                detail=f"Order {o.order_number} must be READY (or CONFIRMED) to dispatch",
            )
        for it in o.items:
            qty_to_load = it.allocated_qty if it.allocated_qty is not None else it.ordered_qty
            required_by_prod[it.product_id] += qty_to_load

    avail_rows = (
        await db.execute(
            select(
                InventoryMovement.product_id,
                func.coalesce(func.sum(InventoryMovement.qty_delta), 0),
            )
            .where(
                InventoryMovement.tenant_id == tenant_id,
                InventoryMovement.delivery_date == payload.delivery_date,
                InventoryMovement.product_id.in_(list(required_by_prod.keys())),
            )
            .group_by(InventoryMovement.product_id)
        )
    ).all()
    avail_map = {pid: Decimal(str(val)) for pid, val in avail_rows}

    shortages = []
    for pid, req_qty in required_by_prod.items():
        have_qty = avail_map.get(pid, Decimal("0"))
        if req_qty > have_qty:
            shortages.append(
                {
                    "product_id": str(pid),
                    "required": str(req_qty),
                    "available": str(have_qty),
                }
            )
    if shortages:
        raise AppError(
            "INSUFFICIENT_STOCK",
            status_code=422,
            detail="Dispatch quantity exceeds available produced stock for delivery_date",
            extra={"shortages": shortages},
        )

    disp_num = f"DSP-{payload.delivery_date.strftime('%y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    disp = Dispatch(
        tenant_id=tenant_id,
        dispatch_number=disp_num,
        delivery_date=payload.delivery_date,
        route_id=payload.route_id,
        driver_id=driver.id,
        vehicle_id=payload.vehicle_id or driver.vehicle_id,
        status=DispatchStatus.LOADED.value,
        created_by_user_id=actor_user_id,
        loaded_at=datetime.now(UTC),
    )
    db.add(disp)
    await db.flush()

    order_map = {o.id: o for o in orders}
    for idx, oid in enumerate(unique_order_ids, start=1):
        o = order_map[oid]
        db.add(
            DispatchItem(
                tenant_id=tenant_id,
                dispatch_id=disp.id,
                order_id=o.id,
                stop_order=idx,
            )
        )
        prev_status = o.status
        o.status = OrderStatus.DISPATCHED.value
        if payload.route_id:
            o.route_id = payload.route_id
        db.add(
            OrderStatusHistory(
                tenant_id=tenant_id,
                order_id=o.id,
                from_status=prev_status,
                to_status=OrderStatus.DISPATCHED.value,
                changed_by_user_id=actor_user_id,
                actor_type="STAFF",
                reason=f"Assigned to dispatch {disp_num}",
            )
        )

    # Deduct stock via DISPATCH_OUT movements
    for pid, req_qty in required_by_prod.items():
        if req_qty > 0:
            db.add(
                InventoryMovement(
                    tenant_id=tenant_id,
                    product_id=pid,
                    delivery_date=payload.delivery_date,
                    movement_type=InventoryMovementType.DISPATCH_OUT.value,
                    qty_delta=-req_qty,
                    reference_type="dispatch",
                    reference_id=disp.id,
                    reason=f"Loaded onto {disp_num}",
                    created_by_user_id=actor_user_id,
                )
            )

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="DISPATCH_CREATED",
        entity_type="dispatch",
        entity_id=disp.id,
        after_state={"dispatch_number": disp_num, "order_count": len(orders)},
    )
    await db.commit()
    loaded = (
        await db.execute(
            select(Dispatch).options(selectinload(Dispatch.items)).where(Dispatch.id == disp.id)
        )
    ).scalar_one()
    return await _serialize_dispatch(db, loaded)


async def list_dispatches(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    delivery_date: date | None = None,
    driver_id: uuid.UUID | None = None,
) -> list[DispatchResponse]:
    stmt = (
        select(Dispatch)
        .options(selectinload(Dispatch.items))
        .where(Dispatch.tenant_id == tenant_id)
    )
    if delivery_date is not None:
        stmt = stmt.where(Dispatch.delivery_date == delivery_date)
    if driver_id is not None:
        stmt = stmt.where(Dispatch.driver_id == driver_id)
    stmt = stmt.order_by(Dispatch.created_at.desc())
    rows = list((await db.execute(stmt)).scalars().all())
    return [await _serialize_dispatch(db, d) for d in rows]


async def get_driver_for_user(
    db: AsyncSession, *, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> Driver:
    drv = (
        await db.execute(
            select(Driver).where(Driver.tenant_id == tenant_id, Driver.user_id == user_id)
        )
    ).scalar_one_or_none()
    if drv is None:
        raise AppError("DRIVER_PROFILE_NOT_FOUND", status_code=403, detail="No driver profile linked to user")
    return drv


async def confirm_delivery(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    payload: DeliveryConfirmRequest,
    idempotency_key: str | None = None,
    enforced_driver_id: uuid.UUID | None = None,
) -> DeliveryResponse:
    if payload.status not in {s.value for s in DeliveryStatus}:
        raise AppError("VALIDATION_ERROR", status_code=422, detail="Invalid delivery status")

    # Idempotency replay check
    if idempotency_key:
        existing_idem = (
            await db.execute(
                select(Delivery)
                .options(selectinload(Delivery.items))
                .where(
                    Delivery.tenant_id == tenant_id,
                    Delivery.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing_idem is not None:
            return DeliveryResponse.model_validate(existing_idem)

    disp = (
        await db.execute(
            select(Dispatch)
            .options(selectinload(Dispatch.items))
            .where(Dispatch.tenant_id == tenant_id, Dispatch.id == payload.dispatch_id)
        )
    ).scalar_one_or_none()
    if disp is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Dispatch not found")

    if enforced_driver_id is not None and disp.driver_id != enforced_driver_id:
        raise AppError("FORBIDDEN", status_code=403, detail="Dispatch belongs to another driver")

    if not any(di.order_id == payload.order_id for di in disp.items):
        raise AppError("NOT_FOUND", status_code=404, detail="Order not in this dispatch")

    # Lock order row
    order = (
        await db.execute(
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.tenant_id == tenant_id, Order.id == payload.order_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if order is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Order not found")

    # Prevent duplicate delivery for same order
    existing_deliv = (
        await db.execute(
            select(Delivery)
            .options(selectinload(Delivery.items))
            .where(Delivery.tenant_id == tenant_id, Delivery.order_id == order.id)
        )
    ).scalar_one_or_none()
    if existing_deliv is not None:
        if idempotency_key and existing_deliv.idempotency_key == idempotency_key:
            return DeliveryResponse.model_validate(existing_deliv)
        raise AppError(
            "DELIVERY_ALREADY_CONFIRMED",
            status_code=409,
            detail="Delivery already confirmed for this order",
        )

    input_qty_map = {it.order_item_id: it.delivered_qty for it in payload.items}

    delivered_subtotal = Decimal("0.00")
    deliv_item_rows: list[DeliveryItem] = []

    for oi in order.items:
        if payload.status in (DeliveryStatus.SHOP_CLOSED.value, DeliveryStatus.CUSTOMER_REFUSED.value):
            deliv_qty = Decimal("0")
        elif payload.status == DeliveryStatus.DELIVERED_FULL.value and not input_qty_map:
            deliv_qty = oi.allocated_qty if oi.allocated_qty is not None else oi.ordered_qty
        else:
            deliv_qty = input_qty_map.get(oi.id, Decimal("0"))

        max_allowed = oi.ordered_qty
        if deliv_qty > max_allowed:
            raise AppError(
                "DELIVERED_EXCEEDS_ORDERED",
                status_code=422,
                detail="Delivered quantity cannot exceed ordered quantity",
            )
        line_total = _q2(deliv_qty * oi.unit_price)
        delivered_subtotal += line_total
        deliv_item_rows.append(
            DeliveryItem(
                tenant_id=tenant_id,
                order_item_id=oi.id,
                product_id=oi.product_id,
                ordered_qty=oi.ordered_qty,
                delivered_qty=deliv_qty,
                unit_price_snapshot=oi.unit_price,
                line_total=line_total,
                cost_price_snapshot=oi.cost_price_snapshot,
            )
        )

    delivered_subtotal = _q2(delivered_subtotal)
    # Proportional discount & delivery fee rule (docs/FINANCIAL_RULES.md §3.4)
    if delivered_subtotal == Decimal("0.00"):
        delivered_discount = Decimal("0.00")
        delivered_fee = Decimal("0.00")
        delivered_total = Decimal("0.00")
    else:
        if order.subtotal_amount > 0 and order.discount_amount > 0:
            delivered_discount = _q2(order.discount_amount * delivered_subtotal / order.subtotal_amount)
        else:
            delivered_discount = Decimal("0.00")
        delivered_fee = order.delivery_fee
        delivered_total = _q2(max(Decimal("0.00"), delivered_subtotal - delivered_discount + delivered_fee))

    delivery = Delivery(
        tenant_id=tenant_id,
        dispatch_id=disp.id,
        order_id=order.id,
        driver_id=disp.driver_id,
        status=payload.status,
        delivered_subtotal=delivered_subtotal,
        delivered_discount=delivered_discount,
        delivered_delivery_fee=delivered_fee,
        delivered_total=delivered_total,
        comment=payload.comment,
        idempotency_key=idempotency_key,
        confirmed_by_user_id=actor_user_id,
    )
    db.add(delivery)
    await db.flush()

    for item_row in deliv_item_rows:
        item_row.delivery_id = delivery.id
        db.add(item_row)

    # Post immutable DELIVERY_CHARGE to financial_ledger in the same transaction
    from app.domains.finance.service import post_delivery_charge

    await post_delivery_charge(
        db,
        tenant_id=tenant_id,
        customer_id=order.customer_id,
        order_id=order.id,
        delivery_id=delivery.id,
        delivered_total=delivered_total,
        delivery_date=order.delivery_date,
        actor_user_id=actor_user_id,
    )

    # Transition order status
    prev_status = order.status
    if payload.status == DeliveryStatus.DELIVERED_FULL.value:
        new_order_status = OrderStatus.DELIVERED.value
    elif payload.status == DeliveryStatus.DELIVERED_PARTIAL.value:
        new_order_status = OrderStatus.PARTIALLY_DELIVERED.value
    else:
        new_order_status = OrderStatus.CANCELLED.value
        order.cancellation_reason = f"{payload.status}: {payload.comment or ''}".strip()

    order.status = new_order_status
    db.add(
        OrderStatusHistory(
            tenant_id=tenant_id,
            order_id=order.id,
            from_status=prev_status,
            to_status=new_order_status,
            changed_by_user_id=actor_user_id,
            actor_type="STAFF",
            reason=f"Delivery confirmed: {payload.status}",
        )
    )

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="DELIVERY_CONFIRMED",
        entity_type="delivery",
        entity_id=delivery.id,
        after_state={
            "order_id": str(order.id),
            "status": payload.status,
            "delivered_total": str(delivered_total),
        },
    )
    await db.commit()
    loaded = (
        await db.execute(
            select(Delivery)
            .options(selectinload(Delivery.items))
            .where(Delivery.id == delivery.id)
        )
    ).scalar_one()
    return DeliveryResponse(
        id=loaded.id,
        dispatch_id=loaded.dispatch_id,
        order_id=loaded.order_id,
        driver_id=loaded.driver_id,
        status=loaded.status,
        delivered_subtotal=loaded.delivered_subtotal,
        delivered_discount=loaded.delivered_discount,
        delivered_delivery_fee=loaded.delivered_delivery_fee,
        delivered_total=loaded.delivered_total,
        comment=loaded.comment,
        confirmed_at=loaded.confirmed_at,
        items=[DeliveryItemResponse.model_validate(x) for x in loaded.items],
    )


def export_load_sheet_pdf(disp: DispatchResponse) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(
            f"TandyrOpt Load Sheet — {disp.dispatch_number} ({disp.delivery_date.isoformat()})",
            styles["Heading2"],
        ),
        Paragraph(f"Driver: {disp.driver_name} | Status: {disp.status}", styles["Normal"]),
        Spacer(1, 10),
    ]
    data = [["Stop", "Order #", "Shop", "Address", "Total (KZT)"]]
    for o in disp.orders:
        data.append([str(o.stop_order), o.order_number, o.shop_name, o.address, str(o.total_amount)])
    t = Table(data, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#78350F")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]
        )
    )
    elements.append(t)
    doc.build(elements)
    return buf.getvalue()
