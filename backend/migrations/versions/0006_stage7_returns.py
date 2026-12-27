"""Stage 7: returns and return_items

Revision ID: 0006_stage7_returns
Revises: 0005_stage6_dispatch_delivery
Create Date: 2026-12-28 02:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006_stage7_returns"
down_revision = "0005_stage6_dispatch_delivery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "returns",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("return_number", sa.String(32), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("delivery_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("return_type", sa.String(32), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("total_credit_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "approved_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_returns_tenant_id"),
        sa.UniqueConstraint("tenant_id", "return_number", name="uq_returns_tenant_num"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_returns_tenant_customer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "delivery_id"],
            ["deliveries.tenant_id", "deliveries.id"],
            name="fk_returns_tenant_delivery",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_returns_tenant_order",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "return_type IN ('CURRENT_DELIVERY', 'PRIOR_DELIVERY')",
            name="ck_returns_returns_valid_type",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="ck_returns_returns_valid_status",
        ),
        sa.CheckConstraint("total_credit_amount >= 0", name="ck_returns_returns_non_neg_credit"),
    )
    op.create_index(
        "ix_returns_tenant_customer_created",
        "returns",
        ["tenant_id", "customer_id", "created_at"],
    )

    op.create_table(
        "return_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("return_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("delivery_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("returned_qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("unit_price_snapshot", sa.Numeric(14, 2), nullable=False),
        sa.Column("line_credit_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("condition", sa.String(24), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_return_items_tenant_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "return_id"],
            ["returns.tenant_id", "returns.id"],
            name="fk_return_items_tenant_return",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "delivery_item_id"],
            ["delivery_items.tenant_id", "delivery_items.id"],
            name="fk_return_items_tenant_delivery_item",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_return_items_tenant_product",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("returned_qty > 0", name="ck_return_items_return_items_pos_qty"),
        sa.CheckConstraint("unit_price_snapshot >= 0", name="ck_return_items_return_items_non_neg_price"),
        sa.CheckConstraint("line_credit_amount >= 0", name="ck_return_items_return_items_non_neg_credit"),
        sa.CheckConstraint(
            "condition IN ('STALE', 'DAMAGED', 'WRONG_ITEM', 'UNSOLD')",
            name="ck_return_items_return_items_valid_condition",
        ),
    )


def downgrade() -> None:
    op.drop_table("return_items")
    op.drop_index("ix_returns_tenant_customer_created", table_name="returns")
    op.drop_table("returns")
