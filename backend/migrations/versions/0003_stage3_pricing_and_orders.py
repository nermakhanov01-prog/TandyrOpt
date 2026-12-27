"""Stage 3: pricing engine (price lists, customer prices, quotes) and orders/revisions

Revision ID: 0003_stage3_pricing_orders
Revises: 0002_stage2_customers
Create Date: 2026-12-28 00:45:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_stage3_pricing_orders"
down_revision = "0002_stage2_customers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "price_lists",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "volume_discount_tiers",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("fixed_discount_amount", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("discount_priority", sa.String(32), nullable=False, server_default="BEST_SINGLE"),
        sa.Column("delivery_fee", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("free_delivery_threshold", sa.Numeric(14, 2), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "id", name="uq_price_lists_tenant_id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_price_lists_tenant_code"),
        sa.CheckConstraint("version >= 1", name="ck_price_lists_price_lists_valid_version"),
        sa.CheckConstraint(
            "fixed_discount_amount >= 0",
            name="ck_price_lists_price_lists_non_neg_fixed_discount",
        ),
        sa.CheckConstraint(
            "delivery_fee >= 0", name="ck_price_lists_price_lists_non_neg_delivery_fee"
        ),
        sa.CheckConstraint(
            "free_delivery_threshold IS NULL OR free_delivery_threshold >= 0",
            name="ck_price_lists_price_lists_non_neg_free_delivery_threshold",
        ),
        sa.CheckConstraint(
            "discount_priority IN ('VOLUME_ONLY', 'FIXED_ONLY', 'BEST_SINGLE')",
            name="ck_price_lists_price_lists_valid_discount_priority",
        ),
    )
    op.create_index("ix_price_lists_tenant_active", "price_lists", ["tenant_id", "is_active"])

    # Wire deferred composite FKs from Stage 2 customer_groups & customers -> price_lists
    op.create_foreign_key(
        "fk_customer_groups_tenant_price_list",
        "customer_groups",
        "price_lists",
        ["tenant_id", "default_price_list_id"],
        ["tenant_id", "id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_customers_tenant_price_list",
        "customers",
        "price_lists",
        ["tenant_id", "price_list_id"],
        ["tenant_id", "id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "price_list_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("price_list_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "tenant_id", "price_list_id", "product_id", name="uq_price_list_items_tenant_list_prod"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "price_list_id"],
            ["price_lists.tenant_id", "price_lists.id"],
            name="fk_price_list_items_tenant_list",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_price_list_items_tenant_product",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("unit_price >= 0", name="ck_price_list_items_price_list_items_non_neg_price"),
    )

    op.create_table(
        "customer_prices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "updated_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "tenant_id", "customer_id", "product_id", name="uq_customer_prices_tenant_cust_prod"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_customer_prices_tenant_customer",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_customer_prices_tenant_product",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("unit_price >= 0", name="ck_customer_prices_customer_prices_non_neg_price"),
        sa.CheckConstraint("version >= 1", name="ck_customer_prices_customer_prices_valid_version"),
    )
    op.create_index("ix_customer_prices_tenant_customer", "customer_prices", ["tenant_id", "customer_id"])

    op.create_table(
        "order_quotes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pricing_version", sa.String(64), nullable=False),
        sa.Column("items_snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("subtotal_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("discount_amount", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("delivery_fee", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="KZT"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_by_order_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "id", name="uq_order_quotes_tenant_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_order_quotes_tenant_customer",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("subtotal_amount >= 0", name="ck_order_quotes_order_quotes_non_neg_subtotal"),
        sa.CheckConstraint("discount_amount >= 0", name="ck_order_quotes_order_quotes_non_neg_discount"),
        sa.CheckConstraint("delivery_fee >= 0", name="ck_order_quotes_order_quotes_non_neg_delivery_fee"),
        sa.CheckConstraint("total_amount >= 0", name="ck_order_quotes_order_quotes_non_neg_total"),
    )
    op.create_index(
        "ix_order_quotes_tenant_customer", "order_quotes", ["tenant_id", "customer_id", "created_at"]
    )

    op.create_table(
        "orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("order_number", sa.String(32), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_location_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("route_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="SUBMITTED"),
        sa.Column("payment_status", sa.String(32), nullable=False, server_default="UNPAID"),
        sa.Column("payment_method", sa.String(32), nullable=False),
        sa.Column("order_business_date", sa.Date(), nullable=False),
        sa.Column("production_date", sa.Date(), nullable=False),
        sa.Column("delivery_date", sa.Date(), nullable=False),
        sa.Column("shift_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("preferred_delivery_time", sa.String(64), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("pricing_version", sa.String(64), nullable=False),
        sa.Column("quote_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("subtotal_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("discount_amount", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("delivery_fee", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="KZT"),
        sa.Column("revision_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_post_cutoff_modified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("requires_credit_approval", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "credit_approved_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("cancellation_reason", sa.Text(), nullable=True),
        sa.Column("source", sa.String(24), nullable=False, server_default="CUSTOMER_LINK"),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "id", name="uq_orders_tenant_id"),
        sa.UniqueConstraint("tenant_id", "order_number", name="uq_orders_tenant_number"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_orders_tenant_customer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_location_id"],
            ["customer_locations.tenant_id", "customer_locations.id"],
            name="fk_orders_tenant_location",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "quote_id"],
            ["order_quotes.tenant_id", "order_quotes.id"],
            name="fk_orders_tenant_quote",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT','SUBMITTED','CONFIRMED','IN_PRODUCTION','READY','DISPATCHED','PARTIALLY_DELIVERED','DELIVERED','CANCELLED')",
            name="ck_orders_orders_valid_status",
        ),
        sa.CheckConstraint(
            "payment_status IN ('UNPAID','PARTIALLY_PAID','PAID','OVERPAID')",
            name="ck_orders_orders_valid_payment_status",
        ),
        sa.CheckConstraint(
            "source IN ('CUSTOMER_LINK','ADMIN_MANUAL','REPEAT_ORDER')",
            name="ck_orders_orders_valid_source",
        ),
        sa.CheckConstraint("subtotal_amount >= 0", name="ck_orders_orders_non_neg_subtotal"),
        sa.CheckConstraint("discount_amount >= 0", name="ck_orders_orders_non_neg_discount"),
        sa.CheckConstraint("delivery_fee >= 0", name="ck_orders_orders_non_neg_delivery_fee"),
        sa.CheckConstraint("total_amount >= 0", name="ck_orders_orders_non_neg_total"),
        sa.CheckConstraint("revision_number >= 1", name="ck_orders_orders_valid_revision"),
    )
    op.create_index(
        "uq_orders_tenant_idempotency",
        "orders",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index("ix_orders_tenant_delivery_status", "orders", ["tenant_id", "delivery_date", "status"])
    op.create_index(
        "ix_orders_tenant_customer_created", "orders", ["tenant_id", "customer_id", "created_at"]
    )

    op.create_table(
        "order_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_sku_snapshot", sa.String(64), nullable=False),
        sa.Column("product_name_ru_snapshot", sa.String(200), nullable=False),
        sa.Column("product_name_kk_snapshot", sa.String(200), nullable=False),
        sa.Column("unit_snapshot", sa.String(16), nullable=False),
        sa.Column("ordered_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("allocated_qty", sa.Numeric(12, 3), nullable=True),
        sa.Column("unit_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("discount_amount", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("line_total", sa.Numeric(14, 2), nullable=False),
        sa.Column("price_source", sa.String(32), nullable=False),
        sa.Column("cost_price_snapshot", sa.Numeric(14, 2), nullable=True),
        sa.UniqueConstraint("tenant_id", "id", name="uq_order_items_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id", "order_id", "product_id", name="uq_order_items_tenant_order_prod"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_order_items_tenant_order",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_order_items_tenant_product",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("ordered_qty > 0", name="ck_order_items_order_items_pos_qty"),
        sa.CheckConstraint(
            "allocated_qty IS NULL OR allocated_qty >= 0",
            name="ck_order_items_order_items_non_neg_alloc",
        ),
        sa.CheckConstraint("unit_price >= 0", name="ck_order_items_order_items_non_neg_price"),
        sa.CheckConstraint("discount_amount >= 0", name="ck_order_items_order_items_non_neg_discount"),
        sa.CheckConstraint("line_total >= 0", name="ck_order_items_order_items_non_neg_total"),
        sa.CheckConstraint(
            "price_source IN ('CUSTOMER_PRICE', 'GROUP_PRICE_LIST', 'BASE_PRICE')",
            name="ck_order_items_order_items_valid_price_source",
        ),
    )

    op.create_table(
        "order_status_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_status", sa.String(32), nullable=True),
        sa.Column("to_status", sa.String(32), nullable=False),
        sa.Column(
            "changed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("actor_type", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_order_status_history_tenant_order",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "actor_type IN ('STAFF', 'CUSTOMER', 'SYSTEM')",
            name="ck_order_status_history_order_status_history_valid_actor",
        ),
    )
    op.create_index(
        "ix_order_status_history_tenant_order",
        "order_status_history",
        ["tenant_id", "order_id", "created_at"],
    )

    op.create_table(
        "order_revisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("is_post_cutoff", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "changed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("diff_payload", postgresql.JSONB(), nullable=False),
        sa.Column("snapshot_payload", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "tenant_id", "order_id", "revision_number", name="uq_order_revisions_tenant_order_rev"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_order_revisions_tenant_order",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("revision_number >= 1", name="ck_order_revisions_order_revisions_valid_rev"),
    )


def downgrade() -> None:
    op.drop_table("order_revisions")
    op.drop_index("ix_order_status_history_tenant_order", table_name="order_status_history")
    op.drop_table("order_status_history")
    op.drop_table("order_items")
    op.drop_index("ix_orders_tenant_customer_created", table_name="orders")
    op.drop_index("ix_orders_tenant_delivery_status", table_name="orders")
    op.drop_index("uq_orders_tenant_idempotency", table_name="orders")
    op.drop_table("orders")
    op.drop_index("ix_order_quotes_tenant_customer", table_name="order_quotes")
    op.drop_table("order_quotes")
    op.drop_index("ix_customer_prices_tenant_customer", table_name="customer_prices")
    op.drop_table("customer_prices")
    op.drop_table("price_list_items")
    op.drop_constraint("fk_customers_tenant_price_list", "customers", type_="foreignkey")
    op.drop_constraint("fk_customer_groups_tenant_price_list", "customer_groups", type_="foreignkey")
    op.drop_index("ix_price_lists_tenant_active", table_name="price_lists")
    op.drop_table("price_lists")
