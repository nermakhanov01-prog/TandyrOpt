"""Stage 1: tenants, auth/rbac, audit, jobs, idempotency, product catalog

Revision ID: 0001_stage1_core
Revises:
Create Date: 2026-12-27
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_stage1_core"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("default_currency", sa.String(3), nullable=False, server_default="KZT"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )

    op.create_table(
        "tenant_settings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Almaty"),
        sa.Column("order_cutoff_time", sa.Time(), nullable=False, server_default="21:00:00"),
        sa.Column("cutoff_lead_days", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("default_credit_policy", sa.String(32), nullable=False, server_default="WARN_ONLY"),
        sa.Column("default_delivery_fee", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("free_delivery_threshold", sa.Numeric(14, 2), nullable=True),
        sa.Column("allow_operator_post_cutoff_edit", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("default_locale", sa.String(5), nullable=False, server_default="ru"),
        sa.Column("brand_theme", postgresql.JSONB(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "default_credit_policy IN ('WARN_ONLY', 'REQUIRE_MANAGER_APPROVAL', 'BLOCK_ORDER')",
            name="ck_tenant_settings_valid_credit_policy",
        ),
        sa.CheckConstraint("cutoff_lead_days >= 0 AND cutoff_lead_days <= 7", name="ck_tenant_settings_valid_cutoff_lead"),
        sa.CheckConstraint("default_delivery_fee >= 0", name="ck_tenant_settings_non_negative_delivery_fee"),
    )

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("external_subject_id", sa.String(255), nullable=True, unique=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "tenant_memberships",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("permissions_override", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_membership_tenant_user"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_membership_tenant_id"),
        sa.CheckConstraint(
            "role IN ('OWNER', 'ADMIN', 'OPERATOR', 'BAKER', 'DRIVER', 'ACCOUNTANT')",
            name="ck_tenant_memberships_valid_staff_role",
        ),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor_type", sa.String(16), nullable=False),
        sa.Column("actor_role", sa.String(32), nullable=True),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("before_state", postgresql.JSONB(), nullable=True),
        sa.Column("after_state", postgresql.JSONB(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("ip_address", sa.String(64), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_audit_logs_tenant_created", "audit_logs", ["tenant_id", "created_at"])
    op.create_index("ix_audit_logs_entity", "audit_logs", ["tenant_id", "entity_type", "entity_id"])

    op.create_table(
        "idempotency_keys",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("key", sa.String(128), nullable=False),
        sa.Column("endpoint", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("response_status", sa.SmallInteger(), nullable=True),
        sa.Column("response_body", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "endpoint", "key", name="uq_idempotency_tenant_endpoint_key"),
    )

    op.create_table(
        "background_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True),
        sa.Column("job_type", sa.String(64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("attempts", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.SmallInteger(), nullable=False, server_default="5"),
        sa.Column("run_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.String(128), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_background_jobs_pending_run_at", "background_jobs", ["status", "run_at"])

    op.create_table(
        "product_categories",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("slug", sa.String(64), nullable=False),
        sa.Column("name_ru", sa.String(150), nullable=False),
        sa.Column("name_kk", sa.String(150), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "id", name="uq_product_categories_tenant_id"),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_product_categories_tenant_slug"),
    )
    op.create_index("ix_product_categories_tenant_sort", "product_categories", ["tenant_id", "sort_order"])

    op.create_table(
        "products",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("name_ru", sa.String(200), nullable=False),
        sa.Column("name_kk", sa.String(200), nullable=False),
        sa.Column("description_ru", sa.Text(), nullable=True),
        sa.Column("description_kk", sa.Text(), nullable=True),
        sa.Column("image_url", sa.Text(), nullable=True),
        sa.Column("unit", sa.String(16), nullable=False, server_default="PIECE"),
        sa.Column("qty_precision", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("base_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("cost_price", sa.Numeric(14, 2), nullable=True),
        sa.Column("min_order_qty", sa.Numeric(12, 3), nullable=False, server_default="1"),
        sa.Column("qty_step", sa.Numeric(12, 3), nullable=False, server_default="1"),
        sa.Column("default_reserve_type", sa.String(16), nullable=False, server_default="FIXED"),
        sa.Column("default_reserve_value", sa.Numeric(12, 3), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "id", name="uq_products_tenant_id"),
        sa.UniqueConstraint("tenant_id", "sku", name="uq_products_tenant_sku"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "category_id"],
            ["product_categories.tenant_id", "product_categories.id"],
            name="fk_products_tenant_category",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("unit IN ('PIECE', 'PACK', 'KG')", name="ck_products_valid_product_unit"),
        sa.CheckConstraint("qty_precision >= 0 AND qty_precision <= 3", name="ck_products_valid_qty_precision"),
        sa.CheckConstraint("base_price >= 0", name="ck_products_non_negative_base_price"),
        sa.CheckConstraint("cost_price IS NULL OR cost_price >= 0", name="ck_products_non_negative_cost_price"),
        sa.CheckConstraint("min_order_qty > 0", name="ck_products_positive_min_order_qty"),
        sa.CheckConstraint("qty_step > 0", name="ck_products_positive_qty_step"),
        sa.CheckConstraint("default_reserve_type IN ('FIXED', 'PERCENT')", name="ck_products_valid_default_reserve_type"),
        sa.CheckConstraint("default_reserve_value >= 0", name="ck_products_non_negative_default_reserve_value"),
        sa.CheckConstraint(
            "(unit IN ('PIECE', 'PACK') AND qty_precision = 0 "
            "AND min_order_qty = TRUNC(min_order_qty) AND qty_step = TRUNC(qty_step)) "
            "OR (unit = 'KG')",
            name="ck_products_piece_pack_integer_qty_only",
        ),
    )
    op.create_index("ix_products_tenant_active_sort", "products", ["tenant_id", "is_active", "sort_order"])


def downgrade() -> None:
    op.drop_table("products")
    op.drop_table("product_categories")
    op.drop_table("background_jobs")
    op.drop_table("idempotency_keys")
    op.drop_table("audit_logs")
    op.drop_table("tenant_memberships")
    op.drop_table("users")
    op.drop_table("tenant_settings")
    op.drop_table("tenants")
