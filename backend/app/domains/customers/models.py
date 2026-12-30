from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class PaymentType(StrEnum):
    CASH = "CASH"
    BANK_TRANSFER = "BANK_TRANSFER"
    QR = "QR"
    INVOICE = "INVOICE"
    MIXED = "MIXED"


class CreditPolicy(StrEnum):
    WARN_ONLY = "WARN_ONLY"
    REQUIRE_MANAGER_APPROVAL = "REQUIRE_MANAGER_APPROVAL"
    BLOCK_ORDER = "BLOCK_ORDER"


class ReturnCreditPolicy(StrEnum):
    AUTO_ON_DELIVERY = "AUTO_ON_DELIVERY"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    NO_FINANCIAL_RETURN = "NO_FINANCIAL_RETURN"


class CustomerGroup(Base):
    __tablename__ = "customer_groups"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_customer_groups_tenant_id"),
        UniqueConstraint("tenant_id", "code", name="uq_customer_groups_tenant_code"),
        ForeignKeyConstraint(
            ["tenant_id", "default_price_list_id"],
            ["price_lists.tenant_id", "price_lists.id"],
            name="fk_customer_groups_tenant_price_list",
            ondelete="SET NULL",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name_ru: Mapped[str] = mapped_column(String(150), nullable=False)
    name_kk: Mapped[str] = mapped_column(String(150), nullable=False)
    default_price_list_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class Customer(Base):
    """Wholesale customer card. Strictly NO mutable balance field (ledger is source of truth)."""

    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_customers_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_group_id"],
            ["customer_groups.tenant_id", "customer_groups.id"],
            name="fk_customers_tenant_group",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "price_list_id"],
            ["price_lists.tenant_id", "price_lists.id"],
            name="fk_customers_tenant_price_list",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "payment_type IN ('CASH', 'BANK_TRANSFER', 'QR', 'INVOICE', 'MIXED')",
            name="valid_payment_type",
        ),
        CheckConstraint("payment_term_days >= 0 AND payment_term_days <= 365", name="valid_term_days"),
        ForeignKeyConstraint(
            ["tenant_id", "default_route_id"],
            ["routes.tenant_id", "routes.id"],
            name="fk_customers_tenant_route",
            ondelete="RESTRICT",
        ),
        Index("ix_customers_tenant_active_shop", "tenant_id", "is_active", "shop_name"),
        Index("ix_customers_tenant_phone", "tenant_id", "phone_normalized"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    customer_group_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    shop_name: Mapped[str] = mapped_column(String(200), nullable=False)
    legal_name: Mapped[str | None] = mapped_column(String(250), nullable=True)
    contact_person: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    phone_normalized: Mapped[str] = mapped_column(String(24), nullable=False)
    whatsapp: Mapped[str | None] = mapped_column(String(32), nullable=True)
    payment_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default=PaymentType.CASH.value
    )
    allowed_payment_methods: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=lambda: ["CASH", "BANK_TRANSFER", "QR"]
    )
    payment_term_days: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    price_list_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    default_route_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    preferred_delivery_time: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cooperation_start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    locale: Mapped[str | None] = mapped_column(String(5), nullable=True)
    step_up_pin_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    locations: Mapped[list[CustomerLocation]] = relationship(
        back_populates="customer",
        foreign_keys="[CustomerLocation.tenant_id, CustomerLocation.customer_id]",
        primaryjoin="and_(Customer.tenant_id==CustomerLocation.tenant_id, Customer.id==CustomerLocation.customer_id)",
        cascade="all, delete-orphan",
    )
    credit_settings: Mapped[CustomerCreditSettings | None] = relationship(
        back_populates="customer",
        foreign_keys="[CustomerCreditSettings.tenant_id, CustomerCreditSettings.customer_id]",
        primaryjoin="and_(Customer.tenant_id==CustomerCreditSettings.tenant_id, Customer.id==CustomerCreditSettings.customer_id)",
        uselist=False,
        cascade="all, delete-orphan",
    )


class CustomerLocation(Base):
    __tablename__ = "customer_locations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_customer_locations_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_customer_locations_tenant_customer",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "route_id"],
            ["routes.tenant_id", "routes.id"],
            name="fk_customer_locations_tenant_route",
            ondelete="RESTRICT",
        ),
        Index("ix_customer_locations_tenant_customer", "tenant_id", "customer_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    label: Mapped[str] = mapped_column(String(150), nullable=False, default="Основная точка")
    address: Mapped[str] = mapped_column(Text, nullable=False)
    district: Mapped[str | None] = mapped_column(String(120), nullable=True)
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    route_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    preferred_delivery_time: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    customer: Mapped[Customer] = relationship(
        back_populates="locations",
        foreign_keys=[tenant_id, customer_id],
        primaryjoin="and_(Customer.tenant_id==CustomerLocation.tenant_id, Customer.id==CustomerLocation.customer_id)",
    )


class CustomerCreditSettings(Base):
    __tablename__ = "customer_credit_settings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "customer_id", name="uq_customer_credit_tenant_customer"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_customer_credit_tenant_customer",
            ondelete="CASCADE",
        ),
        CheckConstraint("credit_limit >= 0", name="non_negative_credit_limit"),
        CheckConstraint("payment_term_days >= 0 AND payment_term_days <= 365", name="valid_credit_term"),
        CheckConstraint(
            "credit_policy IN ('WARN_ONLY', 'REQUIRE_MANAGER_APPROVAL', 'BLOCK_ORDER')",
            name="valid_customer_credit_policy",
        ),
        CheckConstraint(
            "return_credit_policy IN ('AUTO_ON_DELIVERY', 'APPROVAL_REQUIRED', 'NO_FINANCIAL_RETURN')",
            name="valid_return_credit_policy",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    credit_limit: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    payment_term_days: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    credit_policy: Mapped[str] = mapped_column(
        String(32), nullable=False, default=CreditPolicy.WARN_ONLY.value
    )
    returns_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    return_credit_policy: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ReturnCreditPolicy.APPROVAL_REQUIRED.value
    )
    override_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    override_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    customer: Mapped[Customer] = relationship(
        back_populates="credit_settings",
        foreign_keys=[tenant_id, customer_id],
        primaryjoin="and_(Customer.tenant_id==CustomerCreditSettings.tenant_id, Customer.id==CustomerCreditSettings.customer_id)",
    )


class CustomerAccessToken(Base):
    """Stores ONLY HMAC-SHA256 hash of personal link tokens, never plaintext."""

    __tablename__ = "customer_access_tokens"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_customer_tokens_tenant_customer",
            ondelete="CASCADE",
        ),
        Index("ix_customer_access_tokens_hash", "token_hash", unique=True),
        Index("ix_customer_access_tokens_tenant_customer", "tenant_id", "customer_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    token_prefix: Mapped[str] = mapped_column(String(8), nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
