"""Remediation: complete ledger operations, credit allocations, snapshots and integrity

Revision ID: 0009_remediation
Revises: 0008_stage9_notifications
Create Date: 2026-12-28 16:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009_remediation"
down_revision = "0008_stage9_notifications"
branch_labels = None
depends_on = None

CHECKS = [
    (
        "payments", "status", "payments_valid_status",
        "status IN ('PENDING', 'CONFIRMED', 'REVERSED')",
        "status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'REVERSED')",
    ),
    (
        "financial_ledger", "operation_type", "ledger_valid_op_type",
        "operation_type IN ('OPENING_BALANCE','DELIVERY_CHARGE','RETURN_CREDIT','PAYMENT','MANUAL_ADJUSTMENT_DEBIT','MANUAL_ADJUSTMENT_CREDIT','PENALTY','REVERSAL')",
        "operation_type IN ('OPENING_BALANCE','DELIVERY_CHARGE','RETURN_CREDIT','PAYMENT','MANUAL_ADJUSTMENT_DEBIT','MANUAL_ADJUSTMENT_CREDIT','PENALTY','DISCOUNT_CREDIT','REFUND','ADJUSTMENT','REVERSAL')",
    ),
    (
        "cash_collections", "status", "cash_collections_valid_status",
        "status IN ('WITH_DRIVER', 'HANDED_OVER', 'DISCREPANCY')",
        "status IN ('WITH_DRIVER', 'HANDED_OVER', 'DISCREPANCY', 'CANCELLED')",
    ),
    (
        "return_items", "condition", "return_items_valid_condition",
        "condition IN ('STALE', 'DAMAGED', 'WRONG_ITEM', 'UNSOLD')",
        "condition IN ('STALE', 'DAMAGED', 'WRONG_ITEM', 'UNSOLD', 'REFUSED', 'DEFECT', 'EXPIRED', 'UNSOLD_AGREED')",
    ),
]

FKS = [
    ("fk_orders_tenant_route", "orders", "route_id", "routes"),
    ("fk_orders_tenant_shift", "orders", "shift_id", "production_shifts"),
    ("fk_customers_tenant_route", "customers", "default_route_id", "routes"),
    ("fk_customer_locations_tenant_route", "customer_locations", "route_id", "routes"),
]


def _replace_check(table: str, column: str, name: str, expr: str) -> None:
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT conname FROM pg_constraint WHERE conrelid = CAST(:t AS regclass) "
            "AND contype = 'c' AND pg_get_constraintdef(oid) LIKE :pat"
        ),
        {"t": table, "pat": f"%({column})::text%"},
    ).scalars().all()
    for r in rows:
        op.execute(f'ALTER TABLE {table} DROP CONSTRAINT "{r}"')
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, expr)


def upgrade() -> None:
    for table, column, name, _old, new in CHECKS:
        _replace_check(table, column, name, new)

    op.add_column("payments", sa.Column("rejection_reason", sa.Text(), nullable=True))
    op.add_column("payments", sa.Column("explicit_allocations", postgresql.JSONB(), nullable=True))

    op.alter_column("payment_allocations", "payment_id", nullable=True)
    op.add_column(
        "payment_allocations",
        sa.Column("credit_ledger_entry_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_payment_allocs_tenant_credit", "payment_allocations", "financial_ledger",
        ["tenant_id", "credit_ledger_entry_id"], ["tenant_id", "id"], ondelete="RESTRICT",
    )
    op.create_index(
        "ix_payment_allocs_tenant_credit", "payment_allocations", ["tenant_id", "credit_ledger_entry_id"]
    )
    op.execute(
        "UPDATE payment_allocations pa SET credit_ledger_entry_id = fl.id FROM financial_ledger fl "
        "WHERE fl.tenant_id = pa.tenant_id AND fl.payment_id = pa.payment_id AND fl.operation_type = 'PAYMENT'"
    )

    op.add_column("orders", sa.Column("delivery_fee_rule_snapshot", sa.Numeric(14, 2), nullable=True))
    op.add_column("orders", sa.Column("free_delivery_threshold_snapshot", sa.Numeric(14, 2), nullable=True))
    op.add_column("orders", sa.Column("credit_warning", sa.Text(), nullable=True))

    op.add_column(
        "returns",
        sa.Column("requires_financial_credit", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "users", sa.Column("session_version", sa.Integer(), nullable=False, server_default=sa.text("0"))
    )
    op.add_column("notifications", sa.Column("dedupe_key", sa.String(128), nullable=True))
    op.create_index(
        "uq_notifications_tenant_dedupe", "notifications", ["tenant_id", "dedupe_key"],
        unique=True, postgresql_where=sa.text("dedupe_key IS NOT NULL"),
    )
    op.add_column(
        "tenant_settings",
        sa.Column("auto_confirm_cashier_cash", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("customers", sa.Column("locale", sa.String(5), nullable=True))

    for name, table, col, target in FKS:
        op.execute(
            f"UPDATE {table} t SET {col} = NULL WHERE {col} IS NOT NULL AND NOT EXISTS "
            f"(SELECT 1 FROM {target} r WHERE r.tenant_id = t.tenant_id AND r.id = t.{col})"
        )
        op.create_foreign_key(name, table, target, ["tenant_id", col], ["tenant_id", "id"], ondelete="RESTRICT")


def downgrade() -> None:
    for name, table, _col, _target in FKS:
        op.drop_constraint(name, table, type_="foreignkey")
    op.drop_column("customers", "locale")
    op.drop_column("tenant_settings", "auto_confirm_cashier_cash")
    op.drop_index("uq_notifications_tenant_dedupe", table_name="notifications")
    op.drop_column("notifications", "dedupe_key")
    op.drop_column("users", "session_version")
    op.drop_column("returns", "requires_financial_credit")
    op.drop_column("orders", "credit_warning")
    op.drop_column("orders", "free_delivery_threshold_snapshot")
    op.drop_column("orders", "delivery_fee_rule_snapshot")
    op.execute("DELETE FROM payment_allocations WHERE payment_id IS NULL")
    op.drop_index("ix_payment_allocs_tenant_credit", table_name="payment_allocations")
    op.drop_constraint("fk_payment_allocs_tenant_credit", "payment_allocations", type_="foreignkey")
    op.drop_column("payment_allocations", "credit_ledger_entry_id")
    op.alter_column("payment_allocations", "payment_id", nullable=False)
    op.drop_column("payments", "explicit_allocations")
    op.drop_column("payments", "rejection_reason")
    for table, column, name, old, _new in CHECKS:
        _replace_check(table, column, name, old)
