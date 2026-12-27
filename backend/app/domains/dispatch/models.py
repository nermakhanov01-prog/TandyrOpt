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
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class DispatchStatus(StrEnum):
    DRAFT = "DRAFT"
    LOADED = "LOADED"
    IN_TRANSIT = "IN_TRANSIT"
    COMPLETED = "COMPLETED"


class DeliveryStatus(StrEnum):
    DELIVERED_FULL = "DELIVERED_FULL"
    DELIVERED_PARTIAL = "DELIVERED_PARTIAL"
    SHOP_CLOSED = "SHOP_CLOSED"
    CUSTOMER_REFUSED = "CUSTOMER_REFUSED"


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_vehicles_tenant_id"),
        UniqueConstraint("tenant_id", "plate_number", name="uq_vehicles_tenant_plate"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    plate_number: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    capacity_kg: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class Driver(Base):
    __tablename__ = "drivers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_drivers_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_drivers_tenant_vehicle",
            ondelete="SET NULL",
        ),
        Index(
            "uq_drivers_tenant_user",
            "tenant_id",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class Route(Base):
    __tablename__ = "routes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_routes_tenant_id"),
        UniqueConstraint("tenant_id", "code", name="uq_routes_tenant_code"),
        ForeignKeyConstraint(
            ["tenant_id", "default_driver_id"],
            ["drivers.tenant_id", "drivers.id"],
            name="fk_routes_tenant_driver",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "default_vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_routes_tenant_vehicle",
            ondelete="SET NULL",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    default_driver_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    default_vehicle_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    stops: Mapped[list[RouteStop]] = relationship(
        back_populates="route",
        cascade="all, delete-orphan",
        foreign_keys="[RouteStop.tenant_id, RouteStop.route_id]",
        overlaps="route",
    )


class RouteStop(Base):
    __tablename__ = "route_stops"
    __table_args__ = (
        UniqueConstraint("tenant_id", "route_id", "customer_location_id", name="uq_route_stops_loc"),
        ForeignKeyConstraint(
            ["tenant_id", "route_id"],
            ["routes.tenant_id", "routes.id"],
            name="fk_route_stops_tenant_route",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_location_id"],
            ["customer_locations.tenant_id", "customer_locations.id"],
            name="fk_route_stops_tenant_location",
            ondelete="CASCADE",
        ),
        CheckConstraint("stop_order >= 1", name="route_stops_pos_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    route_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    customer_location_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    stop_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    route: Mapped[Route] = relationship(
        back_populates="stops",
        foreign_keys=[tenant_id, route_id],
        overlaps="stops",
    )


class Dispatch(Base):
    __tablename__ = "dispatches"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_dispatches_tenant_id"),
        UniqueConstraint("tenant_id", "dispatch_number", name="uq_dispatches_tenant_num"),
        ForeignKeyConstraint(
            ["tenant_id", "route_id"],
            ["routes.tenant_id", "routes.id"],
            name="fk_dispatches_tenant_route",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "driver_id"],
            ["drivers.tenant_id", "drivers.id"],
            name="fk_dispatches_tenant_driver",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_dispatches_tenant_vehicle",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "status IN ('DRAFT', 'LOADED', 'IN_TRANSIT', 'COMPLETED')",
            name="dispatches_valid_status",
        ),
        Index("ix_dispatches_tenant_date_driver", "tenant_id", "delivery_date", "driver_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    dispatch_number: Mapped[str] = mapped_column(String(32), nullable=False)
    delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    route_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    driver_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=DispatchStatus.LOADED.value
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    loaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    items: Mapped[list[DispatchItem]] = relationship(
        back_populates="dispatch",
        cascade="all, delete-orphan",
        foreign_keys="[DispatchItem.tenant_id, DispatchItem.dispatch_id]",
        overlaps="dispatch",
    )


class DispatchItem(Base):
    """Links an order to a dispatch. Unique (tenant_id, order_id) prevents double-dispatch."""

    __tablename__ = "dispatch_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "order_id", name="uq_dispatch_items_tenant_order"),
        ForeignKeyConstraint(
            ["tenant_id", "dispatch_id"],
            ["dispatches.tenant_id", "dispatches.id"],
            name="fk_dispatch_items_tenant_dispatch",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_dispatch_items_tenant_order",
            ondelete="RESTRICT",
        ),
        CheckConstraint("stop_order >= 1", name="dispatch_items_pos_stop"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    dispatch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    stop_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    dispatch: Mapped[Dispatch] = relationship(
        back_populates="items",
        foreign_keys=[tenant_id, dispatch_id],
        overlaps="items",
    )


class Delivery(Base):
    """Immutable delivery confirmation record per order. Unique (tenant_id, order_id)."""

    __tablename__ = "deliveries"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_deliveries_tenant_id"),
        UniqueConstraint("tenant_id", "order_id", name="uq_deliveries_tenant_order"),
        ForeignKeyConstraint(
            ["tenant_id", "dispatch_id"],
            ["dispatches.tenant_id", "dispatches.id"],
            name="fk_deliveries_tenant_dispatch",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_deliveries_tenant_order",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "driver_id"],
            ["drivers.tenant_id", "drivers.id"],
            name="fk_deliveries_tenant_driver",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('DELIVERED_FULL','DELIVERED_PARTIAL','SHOP_CLOSED','CUSTOMER_REFUSED')",
            name="deliveries_valid_status",
        ),
        CheckConstraint("delivered_subtotal >= 0", name="deliveries_non_neg_subtotal"),
        CheckConstraint("delivered_discount >= 0", name="deliveries_non_neg_discount"),
        CheckConstraint("delivered_delivery_fee >= 0", name="deliveries_non_neg_fee"),
        CheckConstraint("delivered_total >= 0", name="deliveries_non_neg_total"),
        Index(
            "uq_deliveries_tenant_idempotency",
            "tenant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    dispatch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    driver_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    delivered_subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    delivered_discount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    delivered_delivery_fee: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    delivered_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    confirmed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    confirmed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    items: Mapped[list[DeliveryItem]] = relationship(
        back_populates="delivery",
        cascade="all, delete-orphan",
        foreign_keys="[DeliveryItem.tenant_id, DeliveryItem.delivery_id]",
        overlaps="delivery",
    )


class DeliveryItem(Base):
    __tablename__ = "delivery_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_delivery_items_tenant_id"),
        UniqueConstraint(
            "tenant_id", "delivery_id", "order_item_id", name="uq_delivery_items_pair"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "delivery_id"],
            ["deliveries.tenant_id", "deliveries.id"],
            name="fk_delivery_items_tenant_delivery",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_item_id"],
            ["order_items.tenant_id", "order_items.id"],
            name="fk_delivery_items_tenant_order_item",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_delivery_items_tenant_product",
            ondelete="RESTRICT",
        ),
        CheckConstraint("ordered_qty >= 0", name="delivery_items_non_neg_ordered"),
        CheckConstraint("delivered_qty >= 0", name="delivery_items_non_neg_delivered"),
        CheckConstraint("unit_price_snapshot >= 0", name="delivery_items_non_neg_price"),
        CheckConstraint("line_total >= 0", name="delivery_items_non_neg_total"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    delivery_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    ordered_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    delivered_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_price_snapshot: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    cost_price_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)

    delivery: Mapped[Delivery] = relationship(
        back_populates="items",
        foreign_keys=[tenant_id, delivery_id],
        overlaps="items",
    )
