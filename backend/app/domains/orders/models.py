from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class OrderStatus(StrEnum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    CONFIRMED = "CONFIRMED"
    IN_PRODUCTION = "IN_PRODUCTION"
    READY = "READY"
    DISPATCHED = "DISPATCHED"
    PARTIALLY_DELIVERED = "PARTIALLY_DELIVERED"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class OrderPaymentStatus(StrEnum):
    UNPAID = "UNPAID"
    PARTIALLY_PAID = "PARTIALLY_PAID"
    PAID = "PAID"
    OVERPAID = "OVERPAID"


class OrderSource(StrEnum):
    CUSTOMER_LINK = "CUSTOMER_LINK"
    ADMIN_MANUAL = "ADMIN_MANUAL"
    REPEAT_ORDER = "REPEAT_ORDER"


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_orders_tenant_id"),
        UniqueConstraint("tenant_id", "order_number", name="uq_orders_tenant_number"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_orders_tenant_customer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_location_id"],
            ["customer_locations.tenant_id", "customer_locations.id"],
            name="fk_orders_tenant_location",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "quote_id"],
            ["order_quotes.tenant_id", "order_quotes.id"],
            name="fk_orders_tenant_quote",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "route_id"],
            ["routes.tenant_id", "routes.id"],
            name="fk_orders_tenant_route",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "shift_id"],
            ["production_shifts.tenant_id", "production_shifts.id"],
            name="fk_orders_tenant_shift",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('DRAFT','SUBMITTED','CONFIRMED','IN_PRODUCTION','READY','DISPATCHED','PARTIALLY_DELIVERED','DELIVERED','CANCELLED')",
            name="orders_valid_status",
        ),
        CheckConstraint(
            "payment_status IN ('UNPAID','PARTIALLY_PAID','PAID','OVERPAID')",
            name="orders_valid_payment_status",
        ),
        CheckConstraint(
            "source IN ('CUSTOMER_LINK','ADMIN_MANUAL','REPEAT_ORDER')",
            name="orders_valid_source",
        ),
        CheckConstraint("subtotal_amount >= 0", name="orders_non_neg_subtotal"),
        CheckConstraint("discount_amount >= 0", name="orders_non_neg_discount"),
        CheckConstraint("delivery_fee >= 0", name="orders_non_neg_delivery_fee"),
        CheckConstraint("total_amount >= 0", name="orders_non_neg_total"),
        CheckConstraint("revision_number >= 1", name="orders_valid_revision"),
        Index(
            "uq_orders_tenant_idempotency",
            "tenant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index("ix_orders_tenant_delivery_status", "tenant_id", "delivery_date", "status"),
        Index("ix_orders_tenant_customer_created", "tenant_id", "customer_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    order_number: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    customer_location_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    route_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=OrderStatus.SUBMITTED.value
    )
    payment_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=OrderPaymentStatus.UNPAID.value
    )
    payment_method: Mapped[str] = mapped_column(String(32), nullable=False)
    order_business_date: Mapped[date] = mapped_column(Date, nullable=False)
    production_date: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    shift_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    preferred_delivery_time: Mapped[str | None] = mapped_column(String(64), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    pricing_version: Mapped[str] = mapped_column(String(64), nullable=False)
    quote_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    delivery_fee: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    delivery_fee_rule_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    free_delivery_threshold_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    credit_warning: Mapped[str | None] = mapped_column(Text, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="KZT")
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_post_cutoff_modified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    requires_credit_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    credit_approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(
        String(24), nullable=False, default=OrderSource.CUSTOMER_LINK.value
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    items: Mapped[list[OrderItem]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
        foreign_keys="[OrderItem.tenant_id, OrderItem.order_id]",
        overlaps="order",
    )


class OrderItem(Base):
    """Immutable price and product snapshot at order time."""

    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_order_items_tenant_id"),
        UniqueConstraint("tenant_id", "order_id", "product_id", name="uq_order_items_tenant_order_prod"),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_order_items_tenant_order",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_order_items_tenant_product",
            ondelete="RESTRICT",
        ),
        CheckConstraint("ordered_qty > 0", name="order_items_pos_qty"),
        CheckConstraint("allocated_qty IS NULL OR allocated_qty >= 0", name="order_items_non_neg_alloc"),
        CheckConstraint("unit_price >= 0", name="order_items_non_neg_price"),
        CheckConstraint("discount_amount >= 0", name="order_items_non_neg_discount"),
        CheckConstraint("line_total >= 0", name="order_items_non_neg_total"),
        CheckConstraint(
            "price_source IN ('CUSTOMER_PRICE', 'GROUP_PRICE_LIST', 'BASE_PRICE')",
            name="order_items_valid_price_source",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    product_sku_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    product_name_ru_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    product_name_kk_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_snapshot: Mapped[str] = mapped_column(String(16), nullable=False)
    ordered_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    allocated_qty: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    price_source: Mapped[str] = mapped_column(String(32), nullable=False)
    cost_price_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)

    order: Mapped[Order] = relationship(
        back_populates="items",
        foreign_keys=[tenant_id, order_id],
        overlaps="items",
    )


class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_order_status_history_tenant_order",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "actor_type IN ('STAFF', 'CUSTOMER', 'SYSTEM')",
            name="order_status_history_valid_actor",
        ),
        Index("ix_order_status_history_tenant_order", "tenant_id", "order_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    changed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class OrderRevision(Base):
    __tablename__ = "order_revisions"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "order_id", "revision_number", name="uq_order_revisions_tenant_order_rev"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_order_revisions_tenant_order",
            ondelete="CASCADE",
        ),
        CheckConstraint("revision_number >= 1", name="order_revisions_valid_rev"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    is_post_cutoff: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    changed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    diff_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    snapshot_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
