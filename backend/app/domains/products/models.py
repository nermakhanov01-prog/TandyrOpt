from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class ProductUnit(StrEnum):
    PIECE = "PIECE"
    PACK = "PACK"
    KG = "KG"


class ReserveType(StrEnum):
    FIXED = "FIXED"
    PERCENT = "PERCENT"


class ProductCategory(Base):
    __tablename__ = "product_categories"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_product_categories_tenant_id"),
        UniqueConstraint("tenant_id", "slug", name="uq_product_categories_tenant_slug"),
        Index("ix_product_categories_tenant_sort", "tenant_id", "sort_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    name_ru: Mapped[str] = mapped_column(String(150), nullable=False)
    name_kk: Mapped[str] = mapped_column(String(150), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    products: Mapped[list[Product]] = relationship(back_populates="category")


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_products_tenant_id"),
        UniqueConstraint("tenant_id", "sku", name="uq_products_tenant_sku"),
        ForeignKeyConstraint(
            ["tenant_id", "category_id"],
            ["product_categories.tenant_id", "product_categories.id"],
            name="fk_products_tenant_category",
            ondelete="RESTRICT",
        ),
        CheckConstraint("unit IN ('PIECE', 'PACK', 'KG')", name="valid_product_unit"),
        CheckConstraint("qty_precision >= 0 AND qty_precision <= 3", name="valid_qty_precision"),
        CheckConstraint("base_price >= 0", name="non_negative_base_price"),
        CheckConstraint("cost_price IS NULL OR cost_price >= 0", name="non_negative_cost_price"),
        CheckConstraint("min_order_qty > 0", name="positive_min_order_qty"),
        CheckConstraint("qty_step > 0", name="positive_qty_step"),
        CheckConstraint(
            "default_reserve_type IN ('FIXED', 'PERCENT')", name="valid_default_reserve_type"
        ),
        CheckConstraint("default_reserve_value >= 0", name="non_negative_default_reserve_value"),
        CheckConstraint(
            "(unit IN ('PIECE', 'PACK') AND qty_precision = 0 "
            "AND min_order_qty = TRUNC(min_order_qty) AND qty_step = TRUNC(qty_step)) "
            "OR (unit = 'KG')",
            name="piece_pack_integer_qty_only",
        ),
        Index("ix_products_tenant_active_sort", "tenant_id", "is_active", "sort_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    category_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    name_ru: Mapped[str] = mapped_column(String(200), nullable=False)
    name_kk: Mapped[str] = mapped_column(String(200), nullable=False)
    description_ru: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_kk: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, default=ProductUnit.PIECE)
    qty_precision: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    base_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    cost_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    min_order_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), nullable=False, default=Decimal("1")
    )
    qty_step: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False, default=Decimal("1"))
    default_reserve_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default=ReserveType.FIXED
    )
    default_reserve_value: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), nullable=False, default=Decimal("0")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    category: Mapped[ProductCategory] = relationship(
        back_populates="products",
        foreign_keys=[tenant_id, category_id],
        primaryjoin="and_(Product.tenant_id==ProductCategory.tenant_id, Product.category_id==ProductCategory.id)",
    )
