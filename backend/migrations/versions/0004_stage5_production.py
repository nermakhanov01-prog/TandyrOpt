"""Stage 5: production shifts, plans, order links, items, batches, and inventory movements

Revision ID: 0004_stage5_production
Revises: 0003_stage3_pricing_orders
Create Date: 2026-12-28 01:10:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_stage5_production"
down_revision = "0003_stage3_pricing_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "production_shifts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_production_shifts_tenant_id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_production_shifts_tenant_code"),
    )

    op.create_table(
        "production_plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("production_date", sa.Date(), nullable=False),
        sa.Column("delivery_date", sa.Date(), nullable=False),
        sa.Column("shift_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("parent_plan_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("diff_summary_json", postgresql.JSONB(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_production_plans_tenant_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "shift_id"],
            ["production_shifts.tenant_id", "production_shifts.id"],
            name="fk_production_plans_tenant_shift",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "parent_plan_id"],
            ["production_plans.tenant_id", "production_plans.id"],
            name="fk_production_plans_tenant_parent",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'IN_PROGRESS', 'COMPLETED', 'SUPERSEDED')",
            name="ck_production_plans_production_plans_valid_status",
        ),
        sa.CheckConstraint(
            "revision_number >= 1", name="ck_production_plans_production_plans_valid_rev"
        ),
    )
    op.create_index(
        "ix_production_plans_tenant_delivery",
        "production_plans",
        ["tenant_id", "delivery_date", "status"],
    )

    op.create_table(
        "production_plan_order_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_revision_snapshot", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "plan_id", "order_id", name="uq_plan_order_links_pair"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "plan_id"],
            ["production_plans.tenant_id", "production_plans.id"],
            name="fk_plan_order_links_tenant_plan",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_plan_order_links_tenant_order",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "uq_plan_order_active_link",
        "production_plan_order_links",
        ["tenant_id", "order_id"],
        unique=True,
        postgresql_where=sa.text("is_active = true"),
    )

    op.create_table(
        "production_plan_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ordered_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("reserve_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("planned_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("produced_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("defect_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("good_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("shortage_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("surplus_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_production_plan_items_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id", "plan_id", "product_id", name="uq_production_plan_items_pair"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "plan_id"],
            ["production_plans.tenant_id", "production_plans.id"],
            name="fk_plan_items_tenant_plan",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_plan_items_tenant_product",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("ordered_qty >= 0", name="ck_production_plan_items_plan_items_non_neg_ordered"),
        sa.CheckConstraint("reserve_qty >= 0", name="ck_production_plan_items_plan_items_non_neg_reserve"),
        sa.CheckConstraint("planned_qty >= 0", name="ck_production_plan_items_plan_items_non_neg_planned"),
        sa.CheckConstraint("produced_qty >= 0", name="ck_production_plan_items_plan_items_non_neg_produced"),
        sa.CheckConstraint("defect_qty >= 0", name="ck_production_plan_items_plan_items_non_neg_defect"),
        sa.CheckConstraint("good_qty >= 0", name="ck_production_plan_items_plan_items_non_neg_good"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'IN_PROGRESS', 'DONE')",
            name="ck_production_plan_items_plan_items_valid_status",
        ),
    )

    op.create_table(
        "production_batches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("produced_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("defect_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column(
            "good_qty",
            sa.Numeric(12, 3),
            sa.Computed("produced_qty - defect_qty", persisted=True),
            nullable=False,
        ),
        sa.Column("defect_reason", sa.Text(), nullable=True),
        sa.Column(
            "entered_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_production_batches_tenant_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "plan_id"],
            ["production_plans.tenant_id", "production_plans.id"],
            name="fk_production_batches_tenant_plan",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_production_batches_tenant_product",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("produced_qty > 0", name="ck_production_batches_production_batches_pos_produced"),
        sa.CheckConstraint("defect_qty >= 0", name="ck_production_batches_production_batches_non_neg_defect"),
        sa.CheckConstraint(
            "defect_qty <= produced_qty",
            name="ck_production_batches_production_batches_defect_lte_produced",
        ),
    )
    op.create_index(
        "ix_production_batches_tenant_plan",
        "production_batches",
        ["tenant_id", "plan_id", "product_id"],
    )

    op.create_table(
        "inventory_movements",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("delivery_date", sa.Date(), nullable=False),
        sa.Column("movement_type", sa.String(32), nullable=False),
        sa.Column("qty_delta", sa.Numeric(12, 3), nullable=False),
        sa.Column("reference_type", sa.String(64), nullable=True),
        sa.Column("reference_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_inventory_movements_tenant_product",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "movement_type IN ('PRODUCTION_OUTPUT','DISPATCH_OUT','RETURN_RESTOCK_CURRENT','MANUAL_ADJUSTMENT','WRITEOFF')",
            name="ck_inventory_movements_inventory_movements_valid_type",
        ),
    )
    op.create_index(
        "ix_inventory_movements_tenant_prod_date",
        "inventory_movements",
        ["tenant_id", "product_id", "delivery_date"],
    )


def downgrade() -> None:
    op.drop_index("ix_inventory_movements_tenant_prod_date", table_name="inventory_movements")
    op.drop_table("inventory_movements")
    op.drop_index("ix_production_batches_tenant_plan", table_name="production_batches")
    op.drop_table("production_batches")
    op.drop_table("production_plan_items")
    op.drop_index("uq_plan_order_active_link", table_name="production_plan_order_links")
    op.drop_table("production_plan_order_links")
    op.drop_index("ix_production_plans_tenant_delivery", table_name="production_plans")
    op.drop_table("production_plans")
    op.drop_table("production_shifts")
