from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.types import reject_nulls
from app.domains.audit.service import record_audit_event
from app.domains.products.models import Product, ProductCategory, ProductUnit, ReserveType
from app.domains.products.schemas import (
    ProductCategoryCreate,
    ProductCategoryUpdate,
    ProductCreate,
    ProductUpdate,
    quantize_money,
    validate_quantity_for_unit,
)


async def list_categories(
    db: AsyncSession, *, tenant_id: uuid.UUID, include_inactive: bool = False
) -> list[ProductCategory]:
    stmt = select(ProductCategory).where(ProductCategory.tenant_id == tenant_id)
    if not include_inactive:
        stmt = stmt.where(ProductCategory.is_active.is_(True))
    stmt = stmt.order_by(ProductCategory.sort_order.asc(), ProductCategory.name_ru.asc())
    return list((await db.execute(stmt)).scalars().all())


async def create_category(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    payload: ProductCategoryCreate,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> ProductCategory:
    category = ProductCategory(
        tenant_id=tenant_id,
        slug=payload.slug.strip().lower(),
        name_ru=payload.name_ru.strip(),
        name_kk=payload.name_kk.strip(),
        sort_order=payload.sort_order,
        is_active=payload.is_active,
    )
    db.add(category)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("DUPLICATE_SLUG", status_code=409) from exc

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="product_category.created",
        entity_type="product_category",
        entity_id=category.id,
        after_state={"slug": category.slug, "name_ru": category.name_ru, "name_kk": category.name_kk},
        request_id=request_id,
    )
    await db.commit()
    await db.refresh(category)
    return category


async def update_category(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    category_id: uuid.UUID,
    payload: ProductCategoryUpdate,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> ProductCategory:
    category = (
        await db.execute(
            select(ProductCategory).where(
                ProductCategory.tenant_id == tenant_id,
                ProductCategory.id == category_id,
            )
        )
    ).scalar_one_or_none()
    if category is None:
        raise AppError("CATEGORY_NOT_FOUND", status_code=404)

    updates = reject_nulls(ProductCategory, payload.model_dump(exclude_unset=True))
    before = {k: getattr(category, k) for k in updates}
    for key, value in updates.items():
        setattr(category, key, value.strip() if isinstance(value, str) else value)

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="product_category.updated",
        entity_type="product_category",
        entity_id=category.id,
        before_state=before,
        after_state=updates,
        request_id=request_id,
    )
    await db.commit()
    await db.refresh(category)
    return category


async def list_products(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    category_id: uuid.UUID | None = None,
    search: str | None = None,
    include_archived: bool = False,
) -> list[Product]:
    stmt = select(Product).where(Product.tenant_id == tenant_id)
    if not include_archived:
        stmt = stmt.where(Product.archived_at.is_(None), Product.is_active.is_(True))
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Product.sku.ilike(pattern),
                Product.name_ru.ilike(pattern),
                Product.name_kk.ilike(pattern),
            )
        )
    stmt = stmt.order_by(Product.sort_order.asc(), Product.name_ru.asc())
    return list((await db.execute(stmt)).scalars().all())


async def get_product(
    db: AsyncSession, *, tenant_id: uuid.UUID, product_id: uuid.UUID
) -> Product:
    product = (
        await db.execute(
            select(Product).where(Product.tenant_id == tenant_id, Product.id == product_id)
        )
    ).scalar_one_or_none()
    if product is None:
        raise AppError("PRODUCT_NOT_FOUND", status_code=404)
    return product


async def create_product(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    payload: ProductCreate,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> Product:
    # Verify category belongs to same tenant (also enforced by PostgreSQL composite FK)
    cat = (
        await db.execute(
            select(ProductCategory.id).where(
                ProductCategory.tenant_id == tenant_id,
                ProductCategory.id == payload.category_id,
            )
        )
    ).scalar_one_or_none()
    if cat is None:
        raise AppError("CATEGORY_NOT_FOUND", status_code=404)

    product = Product(
        tenant_id=tenant_id,
        category_id=payload.category_id,
        sku=payload.sku.strip().upper(),
        name_ru=payload.name_ru.strip(),
        name_kk=payload.name_kk.strip(),
        description_ru=payload.description_ru,
        description_kk=payload.description_kk,
        image_url=payload.image_url,
        unit=payload.unit.value,
        qty_precision=payload.qty_precision,
        base_price=quantize_money(payload.base_price),
        cost_price=quantize_money(payload.cost_price) if payload.cost_price is not None else None,
        min_order_qty=payload.min_order_qty,
        qty_step=payload.qty_step,
        default_reserve_type=payload.default_reserve_type.value,
        default_reserve_value=payload.default_reserve_value,
        is_active=payload.is_active,
        sort_order=payload.sort_order,
    )
    db.add(product)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("DUPLICATE_SKU", status_code=409) from exc

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="product.created",
        entity_type="product",
        entity_id=product.id,
        after_state={
            "sku": product.sku,
            "name_ru": product.name_ru,
            "unit": product.unit,
            "base_price": str(product.base_price),
        },
        request_id=request_id,
    )
    await db.commit()
    await db.refresh(product)
    return product


async def update_product(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    payload: ProductUpdate,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> Product:
    product = await get_product(db, tenant_id=tenant_id, product_id=product_id)
    updates = reject_nulls(Product, payload.model_dump(exclude_unset=True))

    if "category_id" in updates and updates["category_id"] is not None:
        cat = (
            await db.execute(
                select(ProductCategory.id).where(
                    ProductCategory.tenant_id == tenant_id,
                    ProductCategory.id == updates["category_id"],
                )
            )
        ).scalar_one_or_none()
        if cat is None:
            raise AppError("CATEGORY_NOT_FOUND", status_code=404)

    effective_unit = ProductUnit(updates.get("unit", product.unit))
    effective_precision = updates.get("qty_precision", product.qty_precision)
    effective_min = updates.get("min_order_qty", product.min_order_qty)
    effective_step = updates.get("qty_step", product.qty_step)
    effective_reserve_type = ReserveType(updates.get("default_reserve_type", product.default_reserve_type))
    effective_reserve_value = updates.get("default_reserve_value", product.default_reserve_value)

    if effective_unit in (ProductUnit.PIECE, ProductUnit.PACK) and effective_precision != 0:
        raise AppError("INVALID_QUANTITY_UNIT", status_code=422)
    validate_quantity_for_unit(effective_min, effective_unit, effective_precision)
    validate_quantity_for_unit(effective_step, effective_unit, effective_precision)
    if (
        effective_unit in (ProductUnit.PIECE, ProductUnit.PACK)
        and effective_reserve_type == ReserveType.FIXED
        and effective_reserve_value != effective_reserve_value.to_integral_value()
    ):
        raise AppError("INVALID_QUANTITY_UNIT", status_code=422)
    if effective_reserve_type == ReserveType.PERCENT and effective_reserve_value > 100:
        raise AppError("VALIDATION_ERROR", status_code=422, detail="Percent reserve cannot exceed 100.")

    before_state = {k: str(getattr(product, k)) for k in updates}
    for key, value in updates.items():
        if key == "sku" and value is not None:
            setattr(product, key, value.strip().upper())
        elif key in ("base_price", "cost_price") and value is not None:
            setattr(product, key, quantize_money(value))
        elif key in ("unit", "default_reserve_type") and value is not None:
            setattr(product, key, value.value if hasattr(value, "value") else value)
        elif isinstance(value, str):
            setattr(product, key, value.strip())
        else:
            setattr(product, key, value)

    after_state = {k: str(getattr(product, k)) for k in updates}

    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("DUPLICATE_SKU", status_code=409) from exc

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="product.updated",
        entity_type="product",
        entity_id=product.id,
        before_state=before_state,
        after_state=after_state,
        request_id=request_id,
    )
    await db.commit()
    await db.refresh(product)
    return product


async def archive_product(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> Product:
    product = await get_product(db, tenant_id=tenant_id, product_id=product_id)
    product.is_active = False
    product.archived_at = datetime.now(UTC)

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="product.archived",
        entity_type="product",
        entity_id=product.id,
        after_state={"is_active": False, "archived_at": product.archived_at.isoformat()},
        request_id=request_id,
    )
    await db.commit()
    await db.refresh(product)
    return product
