from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    text,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class ReturnType(StrEnum):
    CURRENT_DELIVERY = "CURRENT_DELIVERY"
    PRIOR_DELIVERY = "PRIOR_DELIVERY"


class ReturnStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ReturnCondition(StrEnum):
    STALE = "STALE"
    DAMAGED = "DAMAGED"
    WRONG_ITEM = "WRONG_ITEM"
    UNSOLD = "UNSOLD"
    REFUSED = "REFUSED"
    DEFECT = "DEFECT"
    EXPIRED = "EXPIRED"
    UNSOLD_AGREED = "UNSOLD_AGREED"


class ReturnRecord(Base):
    __tablename__ = "returns"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_returns_tenant_id"),
        UniqueConstraint("tenant_id", "return_number", name="uq_returns_tenant_num"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_returns_tenant_customer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "delivery_id"],
            ["deliveries.tenant_id", "deliveries.id"],
            name="fk_returns_tenant_delivery",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_returns_tenant_order",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "return_type IN ('CURRENT_DELIVERY', 'PRIOR_DELIVERY')",
            name="returns_valid_type",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="returns_valid_status",
        ),
        CheckConstraint("total_credit_amount >= 0", name="returns_non_neg_credit"),
        Index("ix_returns_tenant_customer_created", "tenant_id", "customer_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    return_number: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    delivery_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    return_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=ReturnStatus.PENDING.value
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_credit_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    requires_financial_credit: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    items: Mapped[list[ReturnItem]] = relationship(
        back_populates="return_record",
        cascade="all, delete-orphan",
        foreign_keys="[ReturnItem.tenant_id, ReturnItem.return_id]",
        overlaps="return_record",
    )


class ReturnItem(Base):
    __tablename__ = "return_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_return_items_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "return_id"],
            ["returns.tenant_id", "returns.id"],
            name="fk_return_items_tenant_return",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "delivery_item_id"],
            ["delivery_items.tenant_id", "delivery_items.id"],
            name="fk_return_items_tenant_delivery_item",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_return_items_tenant_product",
            ondelete="RESTRICT",
        ),
        CheckConstraint("returned_qty > 0", name="return_items_pos_qty"),
        CheckConstraint("unit_price_snapshot >= 0", name="return_items_non_neg_price"),
        CheckConstraint("line_credit_amount >= 0", name="return_items_non_neg_credit"),
        CheckConstraint(
            "condition IN ('STALE', 'DAMAGED', 'WRONG_ITEM', 'UNSOLD', 'REFUSED', 'DEFECT', 'EXPIRED', 'UNSOLD_AGREED')",
            name="return_items_valid_condition",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    return_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    delivery_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    returned_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_price_snapshot: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_credit_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    condition: Mapped[str] = mapped_column(
        String(24), nullable=False, default=ReturnCondition.STALE.value
    )

    return_record: Mapped[ReturnRecord] = relationship(
        back_populates="items",
        foreign_keys=[tenant_id, return_id],
        overlaps="items",
    )
