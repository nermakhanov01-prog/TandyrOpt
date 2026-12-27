from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class ProductionPlanStatus(StrEnum):
    DRAFT = "DRAFT"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    SUPERSEDED = "SUPERSEDED"


class PlanItemStatus(StrEnum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    DONE = "DONE"


class InventoryMovementType(StrEnum):
    PRODUCTION_OUTPUT = "PRODUCTION_OUTPUT"
    DISPATCH_OUT = "DISPATCH_OUT"
    RETURN_RESTOCK_CURRENT = "RETURN_RESTOCK_CURRENT"
    MANUAL_ADJUSTMENT = "MANUAL_ADJUSTMENT"
    WRITEOFF = "WRITEOFF"


class ProductionShift(Base):
    __tablename__ = "production_shifts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_production_shifts_tenant_id"),
        UniqueConstraint("tenant_id", "code", name="uq_production_shifts_tenant_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class ProductionPlan(Base):
    __tablename__ = "production_plans"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_production_plans_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "shift_id"],
            ["production_shifts.tenant_id", "production_shifts.id"],
            name="fk_production_plans_tenant_shift",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "parent_plan_id"],
            ["production_plans.tenant_id", "production_plans.id"],
            name="fk_production_plans_tenant_parent",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "status IN ('DRAFT', 'IN_PROGRESS', 'COMPLETED', 'SUPERSEDED')",
            name="production_plans_valid_status",
        ),
        CheckConstraint("revision_number >= 1", name="production_plans_valid_rev"),
        Index(
            "ix_production_plans_tenant_delivery",
            "tenant_id",
            "delivery_date",
            "status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    production_date: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    shift_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=ProductionPlanStatus.IN_PROGRESS.value
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    diff_summary_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    items: Mapped[list[ProductionPlanItem]] = relationship(
        back_populates="plan",
        cascade="all, delete-orphan",
        foreign_keys="[ProductionPlanItem.tenant_id, ProductionPlanItem.plan_id]",
        overlaps="plan",
    )


class ProductionPlanOrderLink(Base):
    """Links an order to a production plan. Partial unique index guarantees NO duplicate active inclusion."""

    __tablename__ = "production_plan_order_links"
    __table_args__ = (
        UniqueConstraint("tenant_id", "plan_id", "order_id", name="uq_plan_order_links_pair"),
        ForeignKeyConstraint(
            ["tenant_id", "plan_id"],
            ["production_plans.tenant_id", "production_plans.id"],
            name="fk_plan_order_links_tenant_plan",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_plan_order_links_tenant_order",
            ondelete="RESTRICT",
        ),
        Index(
            "uq_plan_order_active_link",
            "tenant_id",
            "order_id",
            unique=True,
            postgresql_where=text("is_active = true"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_revision_snapshot: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class ProductionPlanItem(Base):
    __tablename__ = "production_plan_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_production_plan_items_tenant_id"),
        UniqueConstraint(
            "tenant_id", "plan_id", "product_id", name="uq_production_plan_items_pair"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "plan_id"],
            ["production_plans.tenant_id", "production_plans.id"],
            name="fk_plan_items_tenant_plan",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_plan_items_tenant_product",
            ondelete="RESTRICT",
        ),
        CheckConstraint("ordered_qty >= 0", name="plan_items_non_neg_ordered"),
        CheckConstraint("reserve_qty >= 0", name="plan_items_non_neg_reserve"),
        CheckConstraint("planned_qty >= 0", name="plan_items_non_neg_planned"),
        CheckConstraint("produced_qty >= 0", name="plan_items_non_neg_produced"),
        CheckConstraint("defect_qty >= 0", name="plan_items_non_neg_defect"),
        CheckConstraint("good_qty >= 0", name="plan_items_non_neg_good"),
        CheckConstraint(
            "status IN ('PENDING', 'IN_PROGRESS', 'DONE')",
            name="plan_items_valid_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    ordered_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    reserve_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), nullable=False, default=Decimal("0")
    )
    planned_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    produced_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), nullable=False, default=Decimal("0")
    )
    defect_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), nullable=False, default=Decimal("0")
    )
    good_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), nullable=False, default=Decimal("0")
    )
    shortage_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), nullable=False, default=Decimal("0")
    )
    surplus_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), nullable=False, default=Decimal("0")
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=PlanItemStatus.PENDING.value
    )

    plan: Mapped[ProductionPlan] = relationship(
        back_populates="items",
        foreign_keys=[tenant_id, plan_id],
        overlaps="items",
    )


class ProductionBatch(Base):
    """Individual baking batch entered by a baker. good_qty is DB-generated: produced_qty - defect_qty."""

    __tablename__ = "production_batches"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_production_batches_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "plan_id"],
            ["production_plans.tenant_id", "production_plans.id"],
            name="fk_production_batches_tenant_plan",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_production_batches_tenant_product",
            ondelete="RESTRICT",
        ),
        CheckConstraint("produced_qty > 0", name="production_batches_pos_produced"),
        CheckConstraint("defect_qty >= 0", name="production_batches_non_neg_defect"),
        CheckConstraint("defect_qty <= produced_qty", name="production_batches_defect_lte_produced"),
        Index("ix_production_batches_tenant_plan", "tenant_id", "plan_id", "product_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    produced_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    defect_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), nullable=False, default=Decimal("0")
    )
    good_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3),
        Computed("produced_qty - defect_qty", persisted=True),
        nullable=False,
    )
    defect_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    entered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class InventoryMovement(Base):
    """Append-only finished-goods stock movements (never restocked by PRIOR_DELIVERY returns)."""

    __tablename__ = "inventory_movements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_inventory_movements_tenant_product",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "movement_type IN ('PRODUCTION_OUTPUT','DISPATCH_OUT','RETURN_RESTOCK_CURRENT','MANUAL_ADJUSTMENT','WRITEOFF')",
            name="inventory_movements_valid_type",
        ),
        Index(
            "ix_inventory_movements_tenant_prod_date",
            "tenant_id",
            "product_id",
            "delivery_date",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    movement_type: Mapped[str] = mapped_column(String(32), nullable=False)
    qty_delta: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    reference_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
