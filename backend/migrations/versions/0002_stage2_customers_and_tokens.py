"""Stage 2: customer groups, customers, locations, credit settings, personal access tokens

Revision ID: 0002_stage2_customers
Revises: 0001_stage1_core
Create Date: 2026-12-28
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_stage2_customers"
down_revision = "0001_stage1_core"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customer_groups",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name_ru", sa.String(150), nullable=False),
        sa.Column("name_kk", sa.String(150), nullable=False),
        sa.Column("default_price_list_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "id", name="uq_customer_groups_tenant_id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_customer_groups_tenant_code"),
    )

    op.create_table(
        "customers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("customer_group_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("shop_name", sa.String(200), nullable=False),
        sa.Column("legal_name", sa.String(250), nullable=True),
        sa.Column("contact_person", sa.String(200), nullable=False),
        sa.Column("phone", sa.String(32), nullable=False),
        sa.Column("phone_normalized", sa.String(24), nullable=False),
        sa.Column("whatsapp", sa.String(32), nullable=True),
        sa.Column("payment_type", sa.String(32), nullable=False, server_default="CASH"),
        sa.Column(
            "allowed_payment_methods",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[\"CASH\",\"BANK_TRANSFER\",\"QR\"]'::jsonb"),
        ),
        sa.Column("payment_term_days", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("price_list_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("default_route_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("preferred_delivery_time", sa.String(64), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cooperation_start_date", sa.Date(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("step_up_pin_hash", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "id", name="uq_customers_tenant_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_group_id"],
            ["customer_groups.tenant_id", "customer_groups.id"],
            name="fk_customers_tenant_group",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "payment_type IN ('CASH', 'BANK_TRANSFER', 'QR', 'INVOICE', 'MIXED')",
            name="ck_customers_valid_payment_type",
        ),
        sa.CheckConstraint(
            "payment_term_days >= 0 AND payment_term_days <= 365",
            name="ck_customers_valid_term_days",
        ),
    )
    op.create_index("ix_customers_tenant_active_shop", "customers", ["tenant_id", "is_active", "shop_name"])
    op.create_index("ix_customers_tenant_phone", "customers", ["tenant_id", "phone_normalized"])

    op.create_table(
        "customer_locations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("label", sa.String(150), nullable=False, server_default="Основная точка"),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("district", sa.String(120), nullable=True),
        sa.Column("latitude", sa.Numeric(9, 6), nullable=True),
        sa.Column("longitude", sa.Numeric(9, 6), nullable=True),
        sa.Column("route_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("preferred_delivery_time", sa.String(64), nullable=True),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "id", name="uq_customer_locations_tenant_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_customer_locations_tenant_customer",
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_customer_locations_tenant_customer", "customer_locations", ["tenant_id", "customer_id"])

    op.create_table(
        "customer_credit_settings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("credit_limit", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("payment_term_days", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("credit_policy", sa.String(32), nullable=False, server_default="WARN_ONLY"),
        sa.Column("returns_allowed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("return_credit_policy", sa.String(32), nullable=False, server_default="APPROVAL_REQUIRED"),
        sa.Column("override_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("override_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "customer_id", name="uq_customer_credit_tenant_customer"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_customer_credit_tenant_customer",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("credit_limit >= 0", name="ck_customer_credit_settings_non_negative_credit_limit"),
        sa.CheckConstraint("payment_term_days >= 0 AND payment_term_days <= 365", name="ck_customer_credit_settings_valid_credit_term"),
        sa.CheckConstraint(
            "credit_policy IN ('WARN_ONLY', 'REQUIRE_MANAGER_APPROVAL', 'BLOCK_ORDER')",
            name="ck_customer_credit_settings_valid_customer_credit_policy",
        ),
        sa.CheckConstraint(
            "return_credit_policy IN ('AUTO_ON_DELIVERY', 'APPROVAL_REQUIRED', 'NO_FINANCIAL_RETURN')",
            name="ck_customer_credit_settings_valid_return_credit_policy",
        ),
    )

    op.create_table(
        "customer_access_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("token_prefix", sa.String(8), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_customer_tokens_tenant_customer",
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_customer_access_tokens_hash", "customer_access_tokens", ["token_hash"], unique=True)
    op.create_index("ix_customer_access_tokens_tenant_customer", "customer_access_tokens", ["tenant_id", "customer_id"])


def downgrade() -> None:
    op.drop_table("customer_access_tokens")
    op.drop_table("customer_credit_settings")
    op.drop_table("customer_locations")
    op.drop_table("customers")
    op.drop_table("customer_groups")
