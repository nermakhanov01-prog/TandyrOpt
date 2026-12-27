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
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class DiscountPriority(StrEnum):
    VOLUME_ONLY = "VOLUME_ONLY"
    FIXED_ONLY = "FIXED_ONLY"
    BEST_SINGLE = "BEST_SINGLE"


class PriceSource(StrEnum):
    CUSTOMER_PRICE = "CUSTOMER_PRICE"
    GROUP_PRICE_LIST = "GROUP_PRICE_LIST"
    BASE_PRICE = "BASE_PRICE"


class PriceList(Base):
    __tablename__ = "price_lists"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_price_lists_tenant_id"),
        UniqueConstraint("tenant_id", "code", name="uq_price_lists_tenant_code"),
        CheckConstraint("version >= 1", name="price_lists_valid_version"),
        CheckConstraint("fixed_discount_amount >= 0", name="price_lists_non_neg_fixed_discount"),
        CheckConstraint("delivery_fee >= 0", name="price_lists_non_neg_delivery_fee"),
        CheckConstraint(
            "free_delivery_threshold IS NULL OR free_delivery_threshold >= 0",
            name="price_lists_non_neg_free_delivery_threshold",
        ),
        CheckConstraint(
            "discount_priority IN ('VOLUME_ONLY', 'FIXED_ONLY', 'BEST_SINGLE')",
            name="price_lists_valid_discount_priority",
        ),
        Index("ix_price_lists_tenant_active", "tenant_id", "is_active"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    volume_discount_tiers: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    fixed_discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    discount_priority: Mapped[str] = mapped_column(
        String(32), nullable=False, default=DiscountPriority.BEST_SINGLE.value
    )
    delivery_fee: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    free_delivery_threshold: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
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

    items: Mapped[list[PriceListItem]] = relationship(
        back_populates="price_list",
        cascade="all, delete-orphan",
        foreign_keys="[PriceListItem.tenant_id, PriceListItem.price_list_id]",
        overlaps="price_list",
    )


class PriceListItem(Base):
    __tablename__ = "price_list_items"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "price_list_id", "product_id", name="uq_price_list_items_tenant_list_prod"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "price_list_id"],
            ["price_lists.tenant_id", "price_lists.id"],
            name="fk_price_list_items_tenant_list",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_price_list_items_tenant_product",
            ondelete="RESTRICT",
        ),
        CheckConstraint("unit_price >= 0", name="price_list_items_non_neg_price"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    price_list_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    price_list: Mapped[PriceList] = relationship(
        back_populates="items",
        foreign_keys=[tenant_id, price_list_id],
        overlaps="items",
    )


class CustomerPrice(Base):
    """Priority 1 individual customer price override."""

    __tablename__ = "customer_prices"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "customer_id", "product_id", name="uq_customer_prices_tenant_cust_prod"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_customer_prices_tenant_customer",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_customer_prices_tenant_product",
            ondelete="RESTRICT",
        ),
        CheckConstraint("unit_price >= 0", name="customer_prices_non_neg_price"),
        CheckConstraint("version >= 1", name="customer_prices_valid_version"),
        Index("ix_customer_prices_tenant_customer", "tenant_id", "customer_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


class OrderQuote(Base):
    """Server-calculated versioned price quote with expiry."""

    __tablename__ = "order_quotes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_order_quotes_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_order_quotes_tenant_customer",
            ondelete="CASCADE",
        ),
        CheckConstraint("subtotal_amount >= 0", name="order_quotes_non_neg_subtotal"),
        CheckConstraint("discount_amount >= 0", name="order_quotes_non_neg_discount"),
        CheckConstraint("delivery_fee >= 0", name="order_quotes_non_neg_delivery_fee"),
        CheckConstraint("total_amount >= 0", name="order_quotes_non_neg_total"),
        Index("ix_order_quotes_tenant_customer", "tenant_id", "customer_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    pricing_version: Mapped[str] = mapped_column(String(64), nullable=False)
    items_snapshot: Mapped[list] = mapped_column(JSONB, nullable=False)
    subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    delivery_fee: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="KZT")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_by_order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
