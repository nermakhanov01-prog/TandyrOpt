from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class LedgerOperationType(StrEnum):
    OPENING_BALANCE = "OPENING_BALANCE"
    DELIVERY_CHARGE = "DELIVERY_CHARGE"
    RETURN_CREDIT = "RETURN_CREDIT"
    PAYMENT = "PAYMENT"
    MANUAL_ADJUSTMENT_DEBIT = "MANUAL_ADJUSTMENT_DEBIT"
    MANUAL_ADJUSTMENT_CREDIT = "MANUAL_ADJUSTMENT_CREDIT"
    PENALTY = "PENALTY"
    DISCOUNT_CREDIT = "DISCOUNT_CREDIT"
    REFUND = "REFUND"
    ADJUSTMENT = "ADJUSTMENT"
    REVERSAL = "REVERSAL"


class PaymentMethod(StrEnum):
    CASH = "CASH"
    KASPI_TRANSFER = "KASPI_TRANSFER"
    BANK_TRANSFER = "BANK_TRANSFER"
    CARD = "CARD"


class PaymentStatus(StrEnum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"
    REVERSED = "REVERSED"


class AllocationMode(StrEnum):
    FIFO = "FIFO"
    EXPLICIT = "EXPLICIT"


class CashCollectionStatus(StrEnum):
    WITH_DRIVER = "WITH_DRIVER"
    HANDED_OVER = "HANDED_OVER"
    DISCREPANCY = "DISCREPANCY"
    CANCELLED = "CANCELLED"


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_payments_tenant_id"),
        UniqueConstraint("tenant_id", "payment_number", name="uq_payments_tenant_num"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_payments_tenant_customer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_payments_tenant_order",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "method IN ('CASH', 'KASPI_TRANSFER', 'BANK_TRANSFER', 'CARD')",
            name="payments_valid_method",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'REVERSED')",
            name="payments_valid_status",
        ),
        CheckConstraint("amount > 0", name="payments_pos_amount"),
        Index(
            "uq_payments_tenant_idempotency",
            "tenant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index("ix_payments_tenant_customer_date", "tenant_id", "customer_id", "payment_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    payment_number: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=PaymentStatus.PENDING.value
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="KZT")
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    reference_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    explicit_allocations: Mapped[list | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    confirmed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class FinancialLedgerEntry(Base):
    """Append-only immutable financial ledger. Protected by PostgreSQL BEFORE UPDATE/DELETE trigger."""

    __tablename__ = "financial_ledger"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_financial_ledger_tenant_id"),
        UniqueConstraint(
            "tenant_id", "customer_id", "entry_seq", name="uq_financial_ledger_cust_seq"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_ledger_tenant_customer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_ledger_tenant_order",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "delivery_id"],
            ["deliveries.tenant_id", "deliveries.id"],
            name="fk_ledger_tenant_delivery",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "return_id"],
            ["returns.tenant_id", "returns.id"],
            name="fk_ledger_tenant_return",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["payments.tenant_id", "payments.id"],
            name="fk_ledger_tenant_payment",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reversed_entry_id"],
            ["financial_ledger.tenant_id", "financial_ledger.id"],
            name="fk_ledger_tenant_reversed",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "operation_type IN ('OPENING_BALANCE','DELIVERY_CHARGE','RETURN_CREDIT','PAYMENT','MANUAL_ADJUSTMENT_DEBIT','MANUAL_ADJUSTMENT_CREDIT','PENALTY','DISCOUNT_CREDIT','REFUND','ADJUSTMENT','REVERSAL')",
            name="ledger_valid_op_type",
        ),
        CheckConstraint("amount_signed <> 0", name="ledger_non_zero_amount"),
        CheckConstraint("entry_seq >= 1", name="ledger_pos_seq"),
        Index(
            "uq_ledger_delivery_charge",
            "tenant_id",
            "delivery_id",
            unique=True,
            postgresql_where=text("delivery_id IS NOT NULL AND operation_type = 'DELIVERY_CHARGE'"),
        ),
        Index(
            "uq_ledger_return_credit",
            "tenant_id",
            "return_id",
            unique=True,
            postgresql_where=text("return_id IS NOT NULL AND operation_type = 'RETURN_CREDIT'"),
        ),
        Index(
            "uq_ledger_payment",
            "tenant_id",
            "payment_id",
            unique=True,
            postgresql_where=text("payment_id IS NOT NULL AND operation_type = 'PAYMENT'"),
        ),
        Index(
            "uq_ledger_reversed_entry",
            "tenant_id",
            "reversed_entry_id",
            unique=True,
            postgresql_where=text("reversed_entry_id IS NOT NULL"),
        ),
        Index(
            "uq_ledger_idempotency",
            "tenant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index(
            "ix_ledger_tenant_cust_effective",
            "tenant_id",
            "customer_id",
            "effective_date",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    entry_seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    operation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_signed: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    balance_after: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="KZT")
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    delivery_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    return_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    reversed_entry_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class PaymentAllocation(Base):
    __tablename__ = "payment_allocations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["payments.tenant_id", "payments.id"],
            name="fk_payment_allocs_tenant_payment",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "charge_ledger_entry_id"],
            ["financial_ledger.tenant_id", "financial_ledger.id"],
            name="fk_payment_allocs_tenant_charge",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "credit_ledger_entry_id"],
            ["financial_ledger.tenant_id", "financial_ledger.id"],
            name="fk_payment_allocs_tenant_credit",
            ondelete="RESTRICT",
        ),
        Index("ix_payment_allocs_tenant_credit", "tenant_id", "credit_ledger_entry_id"),
        CheckConstraint("allocated_amount > 0", name="payment_allocs_pos_amount"),
        CheckConstraint(
            "allocation_mode IN ('FIFO', 'EXPLICIT')",
            name="payment_allocs_valid_mode",
        ),
        Index(
            "ix_payment_allocs_tenant_charge_active",
            "tenant_id",
            "charge_ledger_entry_id",
            "is_active",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    payment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    credit_ledger_entry_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    charge_ledger_entry_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    allocated_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    allocation_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default=AllocationMode.FIFO.value
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class CashHandover(Base):
    """Stage 2/3 of 3-stage cash custody: driver hands cash to cashier/owner. NEVER writes to financial_ledger."""

    __tablename__ = "cash_handovers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_cash_handovers_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "driver_id"],
            ["drivers.tenant_id", "drivers.id"],
            name="fk_cash_handovers_tenant_driver",
            ondelete="RESTRICT",
        ),
        CheckConstraint("expected_amount >= 0", name="cash_handovers_non_neg_expected"),
        CheckConstraint("actual_amount >= 0", name="cash_handovers_non_neg_actual"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    driver_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    expected_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    actual_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    discrepancy_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    handed_over_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class CashCollection(Base):
    """Stage 1 of 3-stage cash custody: driver collects cash from shop."""

    __tablename__ = "cash_collections"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_cash_collections_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "driver_id"],
            ["drivers.tenant_id", "drivers.id"],
            name="fk_cash_collections_tenant_driver",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "dispatch_id"],
            ["dispatches.tenant_id", "dispatches.id"],
            name="fk_cash_collections_tenant_dispatch",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_cash_collections_tenant_customer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_cash_collections_tenant_order",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["payments.tenant_id", "payments.id"],
            name="fk_cash_collections_tenant_payment",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "handover_id"],
            ["cash_handovers.tenant_id", "cash_handovers.id"],
            name="fk_cash_collections_tenant_handover",
            ondelete="SET NULL",
        ),
        CheckConstraint("amount > 0", name="cash_collections_pos_amount"),
        CheckConstraint(
            "status IN ('WITH_DRIVER', 'HANDED_OVER', 'DISCREPANCY', 'CANCELLED')",
            name="cash_collections_valid_status",
        ),
        Index("ix_cash_collections_tenant_driver_status", "tenant_id", "driver_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    driver_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    dispatch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    payment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    handover_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=CashCollectionStatus.WITH_DRIVER.value
    )
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
