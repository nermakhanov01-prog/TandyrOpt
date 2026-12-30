from __future__ import annotations

import uuid
from datetime import UTC, datetime, time
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    Time,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    default_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="KZT")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    settings: Mapped[TenantSettings | None] = relationship(
        back_populates="tenant", uselist=False, cascade="all, delete-orphan"
    )


class TenantSettings(Base):
    __tablename__ = "tenant_settings"
    __table_args__ = (
        CheckConstraint(
            "default_credit_policy IN ('WARN_ONLY', 'REQUIRE_MANAGER_APPROVAL', 'BLOCK_ORDER')",
            name="valid_credit_policy",
        ),
        CheckConstraint("cutoff_lead_days >= 0 AND cutoff_lead_days <= 7", name="valid_cutoff_lead"),
        CheckConstraint("default_delivery_fee >= 0", name="non_negative_delivery_fee"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Almaty")
    order_cutoff_time: Mapped[time] = mapped_column(
        Time, nullable=False, default=lambda: time(21, 0, 0)
    )
    cutoff_lead_days: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    default_credit_policy: Mapped[str] = mapped_column(
        String(32), nullable=False, default="WARN_ONLY"
    )
    default_delivery_fee: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    free_delivery_threshold: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    allow_operator_post_cutoff_edit: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    auto_confirm_cashier_cash: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    default_locale: Mapped[str] = mapped_column(String(5), nullable=False, default="ru")
    brand_theme: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    tenant: Mapped[Tenant] = relationship(back_populates="settings")
