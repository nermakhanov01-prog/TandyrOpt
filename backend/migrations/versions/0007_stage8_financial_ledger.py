"""Stage 8: immutable financial_ledger (with PG immutability trigger), payments, allocations, cash custody

Revision ID: 0007_stage8_financial_ledger
Revises: 0006_stage7_returns
Create Date: 2026-12-28 02:30:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007_stage8_financial_ledger"
down_revision = "0006_stage7_returns"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "payments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("payment_number", sa.String(32), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("method", sa.String(32), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("reference_code", sa.String(128), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "confirmed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_payments_tenant_id"),
        sa.UniqueConstraint("tenant_id", "payment_number", name="uq_payments_tenant_num"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_payments_tenant_customer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_payments_tenant_order",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "method IN ('CASH', 'KASPI_TRANSFER', 'BANK_TRANSFER', 'CARD')",
            name="ck_payments_payments_valid_method",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'CONFIRMED', 'REVERSED')",
            name="ck_payments_payments_valid_status",
        ),
        sa.CheckConstraint("amount > 0", name="ck_payments_payments_pos_amount"),
    )
    op.create_index(
        "uq_payments_tenant_idempotency",
        "payments",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "ix_payments_tenant_customer_date",
        "payments",
        ["tenant_id", "customer_id", "payment_date"],
    )

    op.create_table(
        "financial_ledger",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entry_seq", sa.BigInteger(), nullable=False),
        sa.Column("operation_type", sa.String(32), nullable=False),
        sa.Column("amount_signed", sa.Numeric(14, 2), nullable=False),
        sa.Column("balance_after", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("delivery_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("return_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("payment_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reversed_entry_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_financial_ledger_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id", "customer_id", "entry_seq", name="uq_financial_ledger_cust_seq"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_ledger_tenant_customer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_ledger_tenant_order",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "delivery_id"],
            ["deliveries.tenant_id", "deliveries.id"],
            name="fk_ledger_tenant_delivery",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "return_id"],
            ["returns.tenant_id", "returns.id"],
            name="fk_ledger_tenant_return",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["payments.tenant_id", "payments.id"],
            name="fk_ledger_tenant_payment",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reversed_entry_id"],
            ["financial_ledger.tenant_id", "financial_ledger.id"],
            name="fk_ledger_tenant_reversed",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "operation_type IN ('OPENING_BALANCE','DELIVERY_CHARGE','RETURN_CREDIT','PAYMENT','MANUAL_ADJUSTMENT_DEBIT','MANUAL_ADJUSTMENT_CREDIT','PENALTY','REVERSAL')",
            name="ck_financial_ledger_ledger_valid_op_type",
        ),
        sa.CheckConstraint("amount_signed <> 0", name="ck_financial_ledger_ledger_non_zero_amount"),
        sa.CheckConstraint("entry_seq >= 1", name="ck_financial_ledger_ledger_pos_seq"),
    )
    op.create_index(
        "uq_ledger_delivery_charge",
        "financial_ledger",
        ["tenant_id", "delivery_id"],
        unique=True,
        postgresql_where=sa.text("delivery_id IS NOT NULL AND operation_type = 'DELIVERY_CHARGE'"),
    )
    op.create_index(
        "uq_ledger_return_credit",
        "financial_ledger",
        ["tenant_id", "return_id"],
        unique=True,
        postgresql_where=sa.text("return_id IS NOT NULL AND operation_type = 'RETURN_CREDIT'"),
    )
    op.create_index(
        "uq_ledger_payment",
        "financial_ledger",
        ["tenant_id", "payment_id"],
        unique=True,
        postgresql_where=sa.text("payment_id IS NOT NULL AND operation_type = 'PAYMENT'"),
    )
    op.create_index(
        "uq_ledger_reversed_entry",
        "financial_ledger",
        ["tenant_id", "reversed_entry_id"],
        unique=True,
        postgresql_where=sa.text("reversed_entry_id IS NOT NULL"),
    )
    op.create_index(
        "uq_ledger_idempotency",
        "financial_ledger",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "ix_ledger_tenant_cust_effective",
        "financial_ledger",
        ["tenant_id", "customer_id", "effective_date"],
    )

    # PostgreSQL append-only immutability trigger on financial_ledger
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_financial_ledger_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'financial_ledger is append-only; UPDATE and DELETE are forbidden';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_prevent_financial_ledger_mutation
        BEFORE UPDATE OR DELETE ON financial_ledger
        FOR EACH ROW
        EXECUTE FUNCTION prevent_financial_ledger_mutation();
        """
    )

    op.create_table(
        "payment_allocations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("payment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("charge_ledger_entry_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("allocated_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("allocation_mode", sa.String(16), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["payments.tenant_id", "payments.id"],
            name="fk_payment_allocs_tenant_payment",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "charge_ledger_entry_id"],
            ["financial_ledger.tenant_id", "financial_ledger.id"],
            name="fk_payment_allocs_tenant_charge",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("allocated_amount > 0", name="ck_payment_allocations_payment_allocs_pos_amount"),
        sa.CheckConstraint(
            "allocation_mode IN ('FIFO', 'EXPLICIT')",
            name="ck_payment_allocations_payment_allocs_valid_mode",
        ),
    )
    op.create_index(
        "ix_payment_allocs_tenant_charge_active",
        "payment_allocations",
        ["tenant_id", "charge_ledger_entry_id", "is_active"],
    )

    op.create_table(
        "cash_handovers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("driver_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("expected_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("actual_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("discrepancy_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "received_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("handed_over_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_cash_handovers_tenant_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "driver_id"],
            ["drivers.tenant_id", "drivers.id"],
            name="fk_cash_handovers_tenant_driver",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("expected_amount >= 0", name="ck_cash_handovers_cash_handovers_non_neg_expected"),
        sa.CheckConstraint("actual_amount >= 0", name="ck_cash_handovers_cash_handovers_non_neg_actual"),
    )

    op.create_table(
        "cash_collections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("driver_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dispatch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("payment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("handover_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_cash_collections_tenant_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "driver_id"],
            ["drivers.tenant_id", "drivers.id"],
            name="fk_cash_collections_tenant_driver",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "dispatch_id"],
            ["dispatches.tenant_id", "dispatches.id"],
            name="fk_cash_collections_tenant_dispatch",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_cash_collections_tenant_customer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_cash_collections_tenant_order",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["payments.tenant_id", "payments.id"],
            name="fk_cash_collections_tenant_payment",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "handover_id"],
            ["cash_handovers.tenant_id", "cash_handovers.id"],
            name="fk_cash_collections_tenant_handover",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("amount > 0", name="ck_cash_collections_cash_collections_pos_amount"),
        sa.CheckConstraint(
            "status IN ('WITH_DRIVER', 'HANDED_OVER', 'DISCREPANCY')",
            name="ck_cash_collections_cash_collections_valid_status",
        ),
    )
    op.create_index(
        "ix_cash_collections_tenant_driver_status",
        "cash_collections",
        ["tenant_id", "driver_id", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_cash_collections_tenant_driver_status", table_name="cash_collections")
    op.drop_table("cash_collections")
    op.drop_table("cash_handovers")
    op.drop_index("ix_payment_allocs_tenant_charge_active", table_name="payment_allocations")
    op.drop_table("payment_allocations")
    op.execute("DROP TRIGGER IF EXISTS trg_prevent_financial_ledger_mutation ON financial_ledger;")
    op.execute("DROP FUNCTION IF EXISTS prevent_financial_ledger_mutation();")
    op.drop_index("ix_ledger_tenant_cust_effective", table_name="financial_ledger")
    op.drop_index("uq_ledger_idempotency", table_name="financial_ledger")
    op.drop_index("uq_ledger_reversed_entry", table_name="financial_ledger")
    op.drop_index("uq_ledger_payment", table_name="financial_ledger")
    op.drop_index("uq_ledger_return_credit", table_name="financial_ledger")
    op.drop_index("uq_ledger_delivery_charge", table_name="financial_ledger")
    op.drop_table("financial_ledger")
    op.drop_index("ix_payments_tenant_customer_date", table_name="payments")
    op.drop_index("uq_payments_tenant_idempotency", table_name="payments")
    op.drop_table("payments")
