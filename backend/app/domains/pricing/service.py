from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.core.types import reject_nulls
from app.domains.audit.service import record_audit_event
from app.domains.customers.models import Customer, CustomerGroup
from app.domains.pricing.models import (
    CustomerPrice,
    DiscountPriority,
    OrderQuote,
    PriceList,
    PriceListItem,
    PriceSource,
)
from app.domains.pricing.schemas import (
    CustomerPriceUpsert,
    PriceListCreate,
    PriceListItemInput,
    PriceListUpdate,
    QuoteLineResponse,
    QuoteRequest,
    QuoteResponse,
)
from app.domains.products.models import Product, ProductUnit
from app.domains.products.schemas import quantize_money, validate_quantity_for_unit
from app.domains.tenants.models import Tenant, TenantSettings

QUOTE_TTL_MINUTES = 15


def _is_window_active(
    now: datetime, valid_from: datetime | None, valid_to: datetime | None
) -> bool:
    if valid_from is not None and now < valid_from:
        return False
    if valid_to is not None and now > valid_to:
        return False
    return True


def compute_non_stacking_discount(
    *,
    items_subtotal: Decimal,
    volume_tiers: list[dict] | None,
    fixed_discount_amount: Decimal,
    discount_priority: DiscountPriority,
) -> tuple[Decimal, str]:
    """Deterministic anti-stacking discount engine (Spec §11 / FINANCIAL_RULES §2.2).

    Evaluates eligible volume discount and fixed discount independently and applies at most ONE.
    Always clamped to [0.00, items_subtotal].
    """
    subtotal = quantize_money(items_subtotal)
    if subtotal <= Decimal("0.00"):
        return Decimal("0.00"), "NONE"

    best_tier_pct = Decimal("0.00")
    for tier in volume_tiers or []:
        min_total = Decimal(str(tier.get("min_total", "0")))
        pct = Decimal(str(tier.get("percent", "0")))
        if subtotal >= min_total and pct > best_tier_pct:
            best_tier_pct = pct

    volume_discount = (
        quantize_money(subtotal * best_tier_pct / Decimal("100"))
        if best_tier_pct > Decimal("0")
        else Decimal("0.00")
    )
    fixed_discount = min(quantize_money(fixed_discount_amount), subtotal)

    if discount_priority == DiscountPriority.VOLUME_ONLY:
        chosen = min(volume_discount, subtotal)
        rule = f"VOLUME_{best_tier_pct}%" if chosen > 0 else "NONE"
        return chosen, rule

    if discount_priority == DiscountPriority.FIXED_ONLY:
        return fixed_discount, ("FIXED" if fixed_discount > 0 else "NONE")

    # BEST_SINGLE: choose the strictly larger single discount; never stack.
    if volume_discount >= fixed_discount and volume_discount > Decimal("0.00"):
        return min(volume_discount, subtotal), f"VOLUME_{best_tier_pct}%"
    if fixed_discount > Decimal("0.00"):
        return fixed_discount, "FIXED"
    return Decimal("0.00"), "NONE"


def compute_delivery_fee(
    *,
    items_subtotal: Decimal,
    delivery_fee_rule: Decimal,
    free_delivery_threshold: Decimal | None,
) -> tuple[Decimal, Decimal | None]:
    """Applies delivery fee & free-delivery threshold (FINANCIAL_RULES §2.3)."""
    subtotal = quantize_money(items_subtotal)
    base_fee = quantize_money(delivery_fee_rule)
    if free_delivery_threshold is None:
        return base_fee, None

    threshold = quantize_money(free_delivery_threshold)
    if subtotal >= threshold:
        return Decimal("0.00"), Decimal("0.00")
    return base_fee, quantize_money(threshold - subtotal)


@dataclass(slots=True)
class EffectiveProductPrice:
    product: Product
    unit_price: Decimal
    price_source: PriceSource
    version_token: str


@dataclass(slots=True)
class EffectivePricingContext:
    customer: Customer
    currency: str
    active_price_list: PriceList | None
    delivery_fee_rule: Decimal
    free_delivery_threshold: Decimal | None
    volume_discount_tiers: list[dict]
    fixed_discount_amount: Decimal
    discount_priority: DiscountPriority
    prices_by_product: dict[uuid.UUID, EffectiveProductPrice]
    pricing_version: str


async def resolve_customer_pricing_context(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    at_time: datetime | None = None,
) -> EffectivePricingContext:
    now = at_time or datetime.now(UTC)

    tenant = (
        await db.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    tenant_settings = (
        await db.execute(select(TenantSettings).where(TenantSettings.tenant_id == tenant_id))
    ).scalar_one_or_none()

    customer = (
        await db.execute(
            select(Customer).where(
                Customer.tenant_id == tenant_id,
                Customer.id == customer_id,
                Customer.is_active.is_(True),
                Customer.archived_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if customer is None:
        raise AppError("CUSTOMER_NOT_FOUND", status_code=404)

    # Determine active price list: customer.price_list_id -> customer_group.default_price_list_id
    price_list_id = customer.price_list_id
    if price_list_id is None and customer.customer_group_id is not None:
        grp = (
            await db.execute(
                select(CustomerGroup).where(
                    CustomerGroup.tenant_id == tenant_id,
                    CustomerGroup.id == customer.customer_group_id,
                    CustomerGroup.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if grp is not None:
            price_list_id = grp.default_price_list_id

    active_price_list: PriceList | None = None
    price_list_items_map: dict[uuid.UUID, Decimal] = {}
    if price_list_id is not None:
        pl = (
            await db.execute(
                select(PriceList)
                .options(selectinload(PriceList.items))
                .where(
                    PriceList.tenant_id == tenant_id,
                    PriceList.id == price_list_id,
                    PriceList.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if pl is not None and _is_window_active(now, pl.valid_from, pl.valid_to):
            active_price_list = pl
            price_list_items_map = {item.product_id: quantize_money(item.unit_price) for item in pl.items}

    # Priority 1: individual customer prices active at `now`
    cp_rows = (
        await db.execute(
            select(CustomerPrice).where(
                CustomerPrice.tenant_id == tenant_id,
                CustomerPrice.customer_id == customer_id,
            )
        )
    ).scalars().all()
    customer_prices_map: dict[uuid.UUID, CustomerPrice] = {
        cp.product_id: cp for cp in cp_rows if _is_window_active(now, cp.valid_from, cp.valid_to)
    }

    products = (
        await db.execute(
            select(Product)
            .where(
                Product.tenant_id == tenant_id,
                Product.is_active.is_(True),
                Product.archived_at.is_(None),
            )
            .order_by(Product.sort_order.asc(), Product.name_ru.asc())
        )
    ).scalars().all()

    prices_by_product: dict[uuid.UUID, EffectiveProductPrice] = {}
    version_parts: list[dict] = []

    for prod in products:
        cp = customer_prices_map.get(prod.id)
        if cp is not None:
            unit_price = quantize_money(cp.unit_price)
            source = PriceSource.CUSTOMER_PRICE
            v_tok = f"cp:{cp.version}:{unit_price:.2f}"
        elif prod.id in price_list_items_map and active_price_list is not None:
            unit_price = price_list_items_map[prod.id]
            source = PriceSource.GROUP_PRICE_LIST
            v_tok = f"pl:{active_price_list.id}:{active_price_list.version}:{unit_price:.2f}"
        else:
            unit_price = quantize_money(prod.base_price)
            source = PriceSource.BASE_PRICE
            v_tok = f"base:{unit_price:.2f}"

        prices_by_product[prod.id] = EffectiveProductPrice(
            product=prod,
            unit_price=unit_price,
            price_source=source,
            version_token=v_tok,
        )
        version_parts.append({"p": str(prod.id), "v": v_tok})

    # Delivery & discount rules: active price list overrides tenant_settings defaults
    if active_price_list is not None:
        delivery_fee_rule = quantize_money(active_price_list.delivery_fee)
        free_delivery_threshold = (
            quantize_money(active_price_list.free_delivery_threshold)
            if active_price_list.free_delivery_threshold is not None
            else None
        )
        volume_tiers = list(active_price_list.volume_discount_tiers or [])
        fixed_discount = quantize_money(active_price_list.fixed_discount_amount)
        discount_priority = DiscountPriority(active_price_list.discount_priority)
    else:
        delivery_fee_rule = (
            quantize_money(tenant_settings.default_delivery_fee)
            if tenant_settings is not None
            else Decimal("0.00")
        )
        free_delivery_threshold = (
            quantize_money(tenant_settings.free_delivery_threshold)
            if tenant_settings is not None and tenant_settings.free_delivery_threshold is not None
            else None
        )
        volume_tiers = []
        fixed_discount = Decimal("0.00")
        discount_priority = DiscountPriority.BEST_SINGLE

    hash_payload = {
        "customer_id": str(customer_id),
        "price_list_id": str(active_price_list.id) if active_price_list else None,
        "price_list_version": active_price_list.version if active_price_list else 0,
        "delivery_fee": f"{delivery_fee_rule:.2f}",
        "free_delivery_threshold": (
            f"{free_delivery_threshold:.2f}" if free_delivery_threshold is not None else None
        ),
        "volume_tiers": volume_tiers,
        "fixed_discount": f"{fixed_discount:.2f}",
        "discount_priority": discount_priority.value,
        "products": version_parts,
    }
    pricing_version = hashlib.sha256(
        json.dumps(hash_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:32]

    return EffectivePricingContext(
        customer=customer,
        currency=tenant.default_currency if tenant else "KZT",
        active_price_list=active_price_list,
        delivery_fee_rule=delivery_fee_rule,
        free_delivery_threshold=free_delivery_threshold,
        volume_discount_tiers=volume_tiers,
        fixed_discount_amount=fixed_discount,
        discount_priority=discount_priority,
        prices_by_product=prices_by_product,
        pricing_version=pricing_version,
    )


def validate_product_qty_rules(product: Product, raw_qty: Decimal) -> Decimal:
    """Enforces unit precision, minimum wholesale qty, and exact qty_step multiple."""
    qty = validate_quantity_for_unit(raw_qty, ProductUnit(product.unit), product.qty_precision)
    if qty < product.min_order_qty:
        raise AppError(
            "BELOW_MIN_ORDER_QTY",
            status_code=422,
            detail=f"Minimum order quantity for {product.sku} is {product.min_order_qty}.",
        )
    step = product.qty_step
    if step > Decimal("0"):
        diff = qty - product.min_order_qty
        if diff % step != Decimal("0"):
            raise AppError(
                "INVALID_QTY_STEP",
                status_code=422,
                detail=f"Quantity for {product.sku} must align with step {step}.",
            )
    return qty


def evaluate_quote_lines(
    ctx: EffectivePricingContext, items: list[tuple[uuid.UUID, Decimal]]
) -> tuple[list[QuoteLineResponse], Decimal, Decimal, str, Decimal, Decimal | None, Decimal]:
    """Pure deterministic server-side pricing evaluation."""
    # Merge duplicate product_ids cleanly (or validate uniqueness)
    merged: dict[uuid.UUID, Decimal] = {}
    for product_id, qty in items:
        merged[product_id] = merged.get(product_id, Decimal("0")) + qty

    lines: list[QuoteLineResponse] = []
    subtotal = Decimal("0.00")

    for product_id, raw_qty in merged.items():
        eff = ctx.prices_by_product.get(product_id)
        if eff is None:
            raise AppError("PRODUCT_NOT_FOUND", status_code=404)
        qty = validate_product_qty_rules(eff.product, raw_qty)
        line_total = quantize_money(qty * eff.unit_price)
        subtotal += line_total
        lines.append(
            QuoteLineResponse(
                product_id=eff.product.id,
                sku=eff.product.sku,
                name_ru=eff.product.name_ru,
                name_kk=eff.product.name_kk,
                unit=ProductUnit(eff.product.unit),
                qty=qty,
                unit_price=eff.unit_price,
                base_price=quantize_money(eff.product.base_price),
                line_total=line_total,
                price_source=eff.price_source,
            )
        )

    subtotal = quantize_money(subtotal)
    discount_amount, discount_rule = compute_non_stacking_discount(
        items_subtotal=subtotal,
        volume_tiers=ctx.volume_discount_tiers,
        fixed_discount_amount=ctx.fixed_discount_amount,
        discount_priority=ctx.discount_priority,
    )
    delivery_fee, amount_to_free = compute_delivery_fee(
        items_subtotal=subtotal,
        delivery_fee_rule=ctx.delivery_fee_rule,
        free_delivery_threshold=ctx.free_delivery_threshold,
    )
    total_amount = max(Decimal("0.00"), quantize_money(subtotal + delivery_fee - discount_amount))
    return lines, subtotal, discount_amount, discount_rule, delivery_fee, amount_to_free, total_amount


async def create_customer_quote(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    payload: QuoteRequest,
) -> QuoteResponse:
    now = datetime.now(UTC)
    ctx = await resolve_customer_pricing_context(
        db, tenant_id=tenant_id, customer_id=customer_id, at_time=now
    )
    (
        lines,
        subtotal,
        discount_amount,
        discount_rule,
        delivery_fee,
        amount_to_free,
        total_amount,
    ) = evaluate_quote_lines(ctx, [(i.product_id, i.qty) for i in payload.items])

    expires_at = now + timedelta(minutes=QUOTE_TTL_MINUTES)
    quote = OrderQuote(
        tenant_id=tenant_id,
        customer_id=customer_id,
        pricing_version=ctx.pricing_version,
        items_snapshot=[line.model_dump(mode="json") for line in lines],
        subtotal_amount=subtotal,
        discount_amount=discount_amount,
        delivery_fee=delivery_fee,
        total_amount=total_amount,
        currency=ctx.currency,
        expires_at=expires_at,
        created_at=now,
    )
    db.add(quote)
    await db.commit()
    await db.refresh(quote)

    return QuoteResponse(
        id=quote.id,
        customer_id=customer_id,
        pricing_version=ctx.pricing_version,
        items=lines,
        subtotal_amount=subtotal,
        discount_amount=discount_amount,
        discount_rule_applied=discount_rule,
        delivery_fee=delivery_fee,
        free_delivery_threshold=ctx.free_delivery_threshold,
        amount_to_free_delivery=amount_to_free,
        total_amount=total_amount,
        currency=ctx.currency,
        expires_at=quote.expires_at,
        created_at=quote.created_at,
    )


# ──────────────────────────────────────────────────────────────────────────
# Admin Price Lists & Individual Customer Prices CRUD
# ──────────────────────────────────────────────────────────────────────────


async def list_price_lists(db: AsyncSession, *, tenant_id: uuid.UUID) -> list[PriceList]:
    stmt = (
        select(PriceList)
        .options(selectinload(PriceList.items))
        .where(PriceList.tenant_id == tenant_id)
        .order_by(PriceList.name.asc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def create_price_list(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    payload: PriceListCreate,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> PriceList:
    pl = PriceList(
        tenant_id=tenant_id,
        code=payload.code.strip().lower(),
        name=payload.name.strip(),
        version=1,
        valid_from=payload.valid_from,
        valid_to=payload.valid_to,
        volume_discount_tiers=[t.model_dump(mode="json") for t in payload.volume_discount_tiers],
        fixed_discount_amount=quantize_money(payload.fixed_discount_amount),
        discount_priority=payload.discount_priority.value,
        delivery_fee=quantize_money(payload.delivery_fee),
        free_delivery_threshold=(
            quantize_money(payload.free_delivery_threshold)
            if payload.free_delivery_threshold is not None
            else None
        ),
        is_active=payload.is_active,
    )
    db.add(pl)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("DUPLICATE_SLUG", status_code=409) from exc

    for item in payload.items:
        prod = (
            await db.execute(
                select(Product.id).where(Product.tenant_id == tenant_id, Product.id == item.product_id)
            )
        ).scalar_one_or_none()
        if prod is None:
            await db.rollback()
            raise AppError("PRODUCT_NOT_FOUND", status_code=404)
        db.add(
            PriceListItem(
                tenant_id=tenant_id,
                price_list_id=pl.id,
                product_id=item.product_id,
                unit_price=quantize_money(item.unit_price),
            )
        )

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="price_list.created",
        entity_type="price_list",
        entity_id=pl.id,
        after_state={"code": pl.code, "name": pl.name, "items_count": len(payload.items)},
        request_id=request_id,
    )
    await db.commit()
    return (
        await db.execute(
            select(PriceList).options(selectinload(PriceList.items)).where(PriceList.id == pl.id)
        )
    ).scalar_one()


async def update_price_list(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    price_list_id: uuid.UUID,
    payload: PriceListUpdate,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> PriceList:
    pl = (
        await db.execute(
            select(PriceList)
            .options(selectinload(PriceList.items))
            .where(PriceList.tenant_id == tenant_id, PriceList.id == price_list_id)
        )
    ).scalar_one_or_none()
    if pl is None:
        raise AppError("PRICE_LIST_NOT_FOUND", status_code=404)

    updates = reject_nulls(PriceList, payload.model_dump(exclude_unset=True))
    before = {"version": pl.version, "name": pl.name, "is_active": pl.is_active}
    for key, val in updates.items():
        if key == "volume_discount_tiers" and val is not None:
            pl.volume_discount_tiers = [
                {"min_total": f"{quantize_money(Decimal(str(t['min_total']))):.2f}", "percent": f"{quantize_money(Decimal(str(t['percent']))):.2f}"}
                for t in val
            ]
        elif key in ("fixed_discount_amount", "delivery_fee", "free_delivery_threshold"):
            setattr(pl, key, quantize_money(val) if val is not None else None)
        elif key == "discount_priority" and val is not None:
            pl.discount_priority = val.value if hasattr(val, "value") else val
        elif isinstance(val, str):
            setattr(pl, key, val.strip())
        else:
            setattr(pl, key, val)

    pl.version += 1
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="price_list.updated",
        entity_type="price_list",
        entity_id=pl.id,
        before_state=before,
        after_state={"version": pl.version, "name": pl.name, "is_active": pl.is_active},
        request_id=request_id,
    )
    await db.commit()
    return (
        await db.execute(
            select(PriceList).options(selectinload(PriceList.items)).where(PriceList.id == pl.id)
        )
    ).scalar_one()


async def upsert_price_list_items(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    price_list_id: uuid.UUID,
    items: list[PriceListItemInput],
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> PriceList:
    pl = (
        await db.execute(
            select(PriceList)
            .options(selectinload(PriceList.items))
            .where(PriceList.tenant_id == tenant_id, PriceList.id == price_list_id)
        )
    ).scalar_one_or_none()
    if pl is None:
        raise AppError("PRICE_LIST_NOT_FOUND", status_code=404)

    existing_by_prod = {item.product_id: item for item in pl.items}
    for entry in items:
        prod = (
            await db.execute(
                select(Product.id).where(Product.tenant_id == tenant_id, Product.id == entry.product_id)
            )
        ).scalar_one_or_none()
        if prod is None:
            raise AppError("PRODUCT_NOT_FOUND", status_code=404)
        price = quantize_money(entry.unit_price)
        if entry.product_id in existing_by_prod:
            existing_by_prod[entry.product_id].unit_price = price
            existing_by_prod[entry.product_id].updated_at = datetime.now(UTC)
        else:
            db.add(
                PriceListItem(
                    tenant_id=tenant_id,
                    price_list_id=pl.id,
                    product_id=entry.product_id,
                    unit_price=price,
                )
            )

    pl.version += 1
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="price_list.items_updated",
        entity_type="price_list",
        entity_id=pl.id,
        after_state={"version": pl.version, "updated_items": len(items)},
        request_id=request_id,
    )
    await db.commit()
    return (
        await db.execute(
            select(PriceList).options(selectinload(PriceList.items)).where(PriceList.id == pl.id)
        )
    ).scalar_one()


async def list_customer_prices(
    db: AsyncSession, *, tenant_id: uuid.UUID, customer_id: uuid.UUID | None = None
) -> list[CustomerPrice]:
    stmt = select(CustomerPrice).where(CustomerPrice.tenant_id == tenant_id)
    if customer_id is not None:
        stmt = stmt.where(CustomerPrice.customer_id == customer_id)
    stmt = stmt.order_by(CustomerPrice.updated_at.desc())
    return list((await db.execute(stmt)).scalars().all())


async def upsert_customer_price(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    payload: CustomerPriceUpsert,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> CustomerPrice:
    cust = (
        await db.execute(
            select(Customer.id).where(Customer.tenant_id == tenant_id, Customer.id == payload.customer_id)
        )
    ).scalar_one_or_none()
    if cust is None:
        raise AppError("CUSTOMER_NOT_FOUND", status_code=404)

    prod = (
        await db.execute(
            select(Product.id).where(Product.tenant_id == tenant_id, Product.id == payload.product_id)
        )
    ).scalar_one_or_none()
    if prod is None:
        raise AppError("PRODUCT_NOT_FOUND", status_code=404)

    existing = (
        await db.execute(
            select(CustomerPrice).where(
                CustomerPrice.tenant_id == tenant_id,
                CustomerPrice.customer_id == payload.customer_id,
                CustomerPrice.product_id == payload.product_id,
            )
        )
    ).scalar_one_or_none()

    price = quantize_money(payload.unit_price)
    if existing is not None:
        before = {"unit_price": str(existing.unit_price), "version": existing.version}
        existing.unit_price = price
        existing.valid_from = payload.valid_from
        existing.valid_to = payload.valid_to
        existing.version += 1
        existing.updated_by_user_id = actor_user_id
        existing.updated_at = datetime.now(UTC)
        cp = existing
    else:
        before = None
        cp = CustomerPrice(
            tenant_id=tenant_id,
            customer_id=payload.customer_id,
            product_id=payload.product_id,
            unit_price=price,
            valid_from=payload.valid_from,
            valid_to=payload.valid_to,
            version=1,
            updated_by_user_id=actor_user_id,
        )
        db.add(cp)
        await db.flush()

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="customer_price.upserted",
        entity_type="customer_price",
        entity_id=cp.id,
        before_state=before,
        after_state={
            "customer_id": str(cp.customer_id),
            "product_id": str(cp.product_id),
            "unit_price": f"{cp.unit_price:.2f}",
            "version": cp.version,
        },
        request_id=request_id,
    )
    await db.commit()
    await db.refresh(cp)
    return cp


async def delete_customer_price(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_price_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> None:
    cp = (
        await db.execute(
            select(CustomerPrice).where(
                CustomerPrice.tenant_id == tenant_id, CustomerPrice.id == customer_price_id
            )
        )
    ).scalar_one_or_none()
    if cp is None:
        raise AppError("NOT_FOUND", status_code=404)

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="customer_price.deleted",
        entity_type="customer_price",
        entity_id=cp.id,
        before_state={
            "customer_id": str(cp.customer_id),
            "product_id": str(cp.product_id),
            "unit_price": f"{cp.unit_price:.2f}",
        },
        request_id=request_id,
    )
    await db.delete(cp)
    await db.commit()


async def assign_price_list_to_customer(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    price_list_id: uuid.UUID | None,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> Customer:
    cust = (
        await db.execute(
            select(Customer).where(Customer.tenant_id == tenant_id, Customer.id == customer_id)
        )
    ).scalar_one_or_none()
    if cust is None:
        raise AppError("CUSTOMER_NOT_FOUND", status_code=404)

    if price_list_id is not None:
        pl = (
            await db.execute(
                select(PriceList.id).where(PriceList.tenant_id == tenant_id, PriceList.id == price_list_id)
            )
        ).scalar_one_or_none()
        if pl is None:
            raise AppError("PRICE_LIST_NOT_FOUND", status_code=404)

    before = {"price_list_id": str(cust.price_list_id) if cust.price_list_id else None}
    cust.price_list_id = price_list_id
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="customer.price_list_assigned",
        entity_type="customer",
        entity_id=cust.id,
        before_state=before,
        after_state={"price_list_id": str(price_list_id) if price_list_id else None},
        request_id=request_id,
    )
    await db.commit()
    await db.refresh(cust)
    return cust


async def assign_price_list_to_group(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    price_list_id: uuid.UUID | None,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> CustomerGroup:
    grp = (
        await db.execute(
            select(CustomerGroup).where(
                CustomerGroup.tenant_id == tenant_id, CustomerGroup.id == group_id
            )
        )
    ).scalar_one_or_none()
    if grp is None:
        raise AppError("NOT_FOUND", status_code=404)

    if price_list_id is not None:
        pl = (
            await db.execute(
                select(PriceList.id).where(PriceList.tenant_id == tenant_id, PriceList.id == price_list_id)
            )
        ).scalar_one_or_none()
        if pl is None:
            raise AppError("PRICE_LIST_NOT_FOUND", status_code=404)

    before = {"default_price_list_id": str(grp.default_price_list_id) if grp.default_price_list_id else None}
    grp.default_price_list_id = price_list_id
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="customer_group.price_list_assigned",
        entity_type="customer_group",
        entity_id=grp.id,
        before_state=before,
        after_state={"default_price_list_id": str(price_list_id) if price_list_id else None},
        request_id=request_id,
    )
    await db.commit()
    await db.refresh(grp)
    return grp
