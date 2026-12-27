"""Stage 6: vehicles, drivers, routes, route stops, dispatches, dispatch items, deliveries

Revision ID: 0005_stage6_dispatch_delivery
Revises: 0004_stage5_production
Create Date: 2026-12-28 01:35:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_stage6_dispatch_delivery"
down_revision = "0004_stage5_production"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vehicles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("plate_number", sa.String(32), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("capacity_kg", sa.Numeric(10, 2), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_vehicles_tenant_id"),
        sa.UniqueConstraint("tenant_id", "plate_number", name="uq_vehicles_tenant_plate"),
    )

    op.create_table(
        "drivers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("full_name", sa.String(150), nullable=False),
        sa.Column("phone", sa.String(32), nullable=False),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_drivers_tenant_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_drivers_tenant_vehicle",
            ondelete="SET NULL",
        ),
    )
    op.create_index(
        "uq_drivers_tenant_user",
        "drivers",
        ["tenant_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("user_id IS NOT NULL"),
    )

    op.create_table(
        "routes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("default_driver_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("default_vehicle_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_routes_tenant_id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_routes_tenant_code"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "default_driver_id"],
            ["drivers.tenant_id", "drivers.id"],
            name="fk_routes_tenant_driver",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "default_vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_routes_tenant_vehicle",
            ondelete="SET NULL",
        ),
    )

    op.create_table(
        "route_stops",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("route_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_location_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("stop_order", sa.Integer(), nullable=False),
        sa.UniqueConstraint("tenant_id", "route_id", "customer_location_id", name="uq_route_stops_loc"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "route_id"],
            ["routes.tenant_id", "routes.id"],
            name="fk_route_stops_tenant_route",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_location_id"],
            ["customer_locations.tenant_id", "customer_locations.id"],
            name="fk_route_stops_tenant_location",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("stop_order >= 1", name="ck_route_stops_route_stops_pos_order"),
    )

    op.create_table(
        "dispatches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("dispatch_number", sa.String(32), nullable=False),
        sa.Column("delivery_date", sa.Date(), nullable=False),
        sa.Column("route_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("driver_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("loaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_dispatches_tenant_id"),
        sa.UniqueConstraint("tenant_id", "dispatch_number", name="uq_dispatches_tenant_num"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "route_id"],
            ["routes.tenant_id", "routes.id"],
            name="fk_dispatches_tenant_route",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "driver_id"],
            ["drivers.tenant_id", "drivers.id"],
            name="fk_dispatches_tenant_driver",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_dispatches_tenant_vehicle",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'LOADED', 'IN_TRANSIT', 'COMPLETED')",
            name="ck_dispatches_dispatches_valid_status",
        ),
    )
    op.create_index(
        "ix_dispatches_tenant_date_driver",
        "dispatches",
        ["tenant_id", "delivery_date", "driver_id"],
    )

    op.create_table(
        "dispatch_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("dispatch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("stop_order", sa.Integer(), nullable=False),
        sa.UniqueConstraint("tenant_id", "order_id", name="uq_dispatch_items_tenant_order"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "dispatch_id"],
            ["dispatches.tenant_id", "dispatches.id"],
            name="fk_dispatch_items_tenant_dispatch",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_dispatch_items_tenant_order",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("stop_order >= 1", name="ck_dispatch_items_dispatch_items_pos_stop"),
    )

    op.create_table(
        "deliveries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("dispatch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("driver_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("delivered_subtotal", sa.Numeric(14, 2), nullable=False),
        sa.Column("delivered_discount", sa.Numeric(14, 2), nullable=False),
        sa.Column("delivered_delivery_fee", sa.Numeric(14, 2), nullable=False),
        sa.Column("delivered_total", sa.Numeric(14, 2), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column(
            "confirmed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_deliveries_tenant_id"),
        sa.UniqueConstraint("tenant_id", "order_id", name="uq_deliveries_tenant_order"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "dispatch_id"],
            ["dispatches.tenant_id", "dispatches.id"],
            name="fk_deliveries_tenant_dispatch",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_deliveries_tenant_order",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "driver_id"],
            ["drivers.tenant_id", "drivers.id"],
            name="fk_deliveries_tenant_driver",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('DELIVERED_FULL','DELIVERED_PARTIAL','SHOP_CLOSED','CUSTOMER_REFUSED')",
            name="ck_deliveries_deliveries_valid_status",
        ),
        sa.CheckConstraint("delivered_subtotal >= 0", name="ck_deliveries_deliveries_non_neg_subtotal"),
        sa.CheckConstraint("delivered_discount >= 0", name="ck_deliveries_deliveries_non_neg_discount"),
        sa.CheckConstraint("delivered_delivery_fee >= 0", name="ck_deliveries_deliveries_non_neg_fee"),
        sa.CheckConstraint("delivered_total >= 0", name="ck_deliveries_deliveries_non_neg_total"),
    )
    op.create_index(
        "uq_deliveries_tenant_idempotency",
        "deliveries",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "delivery_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("delivery_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ordered_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("delivered_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("unit_price_snapshot", sa.Numeric(14, 2), nullable=False),
        sa.Column("line_total", sa.Numeric(14, 2), nullable=False),
        sa.Column("cost_price_snapshot", sa.Numeric(14, 2), nullable=True),
        sa.UniqueConstraint("tenant_id", "id", name="uq_delivery_items_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id", "delivery_id", "order_item_id", name="uq_delivery_items_pair"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "delivery_id"],
            ["deliveries.tenant_id", "deliveries.id"],
            name="fk_delivery_items_tenant_delivery",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_item_id"],
            ["order_items.tenant_id", "order_items.id"],
            name="fk_delivery_items_tenant_order_item",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_delivery_items_tenant_product",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("ordered_qty >= 0", name="ck_delivery_items_delivery_items_non_neg_ordered"),
        sa.CheckConstraint("delivered_qty >= 0", name="ck_delivery_items_delivery_items_non_neg_delivered"),
        sa.CheckConstraint("unit_price_snapshot >= 0", name="ck_delivery_items_delivery_items_non_neg_price"),
        sa.CheckConstraint("line_total >= 0", name="ck_delivery_items_delivery_items_non_neg_total"),
    )


def downgrade() -> None:
    op.drop_table("delivery_items")
    op.drop_index("uq_deliveries_tenant_idempotency", table_name="deliveries")
    op.drop_table("deliveries")
    op.drop_table("dispatch_items")
    op.drop_index("ix_dispatches_tenant_date_driver", table_name="dispatches")
    op.drop_table("dispatches")
    op.drop_table("route_stops")
    op.drop_table("routes")
    op.drop_index("uq_drivers_tenant_user", table_name="drivers")
    op.drop_table("drivers")
    op.drop_table("vehicles")
