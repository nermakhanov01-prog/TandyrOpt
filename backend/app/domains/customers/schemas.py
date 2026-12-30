from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator

from app.core.types import MAX_MONEY
from app.domains.customers.models import CreditPolicy, PaymentType, ReturnCreditPolicy
from app.domains.products.schemas import quantize_money


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D+", "", phone or "")
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    return digits


class CustomerGroupCreate(BaseModel):
    code: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9\-_]*$")
    name_ru: str = Field(min_length=1, max_length=150)
    name_kk: str = Field(min_length=1, max_length=150)


class CustomerGroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    code: str
    name_ru: str
    name_kk: str
    is_active: bool


class CustomerLocationCreate(BaseModel):
    label: str = Field(default="Основная точка", min_length=1, max_length=150)
    address: str = Field(min_length=3, max_length=500)
    district: str | None = Field(default=None, max_length=120)
    latitude: Decimal | None = Field(default=None, ge=Decimal("-90"), le=Decimal("90"))
    longitude: Decimal | None = Field(default=None, ge=Decimal("-180"), le=Decimal("180"))
    route_id: uuid.UUID | None = None
    preferred_delivery_time: str | None = Field(default=None, max_length=64)
    is_primary: bool = False


class CustomerLocationUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=150)
    address: str | None = Field(default=None, min_length=3, max_length=500)
    district: str | None = Field(default=None, max_length=120)
    latitude: Decimal | None = Field(default=None, ge=Decimal("-90"), le=Decimal("90"))
    longitude: Decimal | None = Field(default=None, ge=Decimal("-180"), le=Decimal("180"))
    route_id: uuid.UUID | None = None
    preferred_delivery_time: str | None = Field(default=None, max_length=64)
    is_primary: bool | None = None
    is_active: bool | None = None


class CustomerLocationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    customer_id: uuid.UUID
    label: str
    address: str
    district: str | None
    latitude: Decimal | None
    longitude: Decimal | None
    route_id: uuid.UUID | None
    preferred_delivery_time: str | None
    is_primary: bool
    is_active: bool


class CustomerCreditSettingsInput(BaseModel):
    credit_limit: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"), le=MAX_MONEY)
    payment_term_days: int = Field(default=0, ge=0, le=365)
    credit_policy: CreditPolicy = CreditPolicy.WARN_ONLY
    returns_allowed: bool = True
    return_credit_policy: ReturnCreditPolicy = ReturnCreditPolicy.APPROVAL_REQUIRED


class CustomerCreditSettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    credit_limit: Decimal
    payment_term_days: int
    credit_policy: CreditPolicy
    returns_allowed: bool
    return_credit_policy: ReturnCreditPolicy
    override_until: datetime | None
    override_reason: str | None

    @field_serializer("credit_limit")
    def serialize_limit(self, value: Decimal) -> str:
        return f"{quantize_money(value):.2f}"


class CustomerCreate(BaseModel):
    shop_name: str = Field(min_length=1, max_length=200)
    legal_name: str | None = Field(default=None, max_length=250)
    contact_person: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=7, max_length=32)
    whatsapp: str | None = Field(default=None, max_length=32)
    customer_group_id: uuid.UUID | None = None
    payment_type: PaymentType = PaymentType.CASH
    allowed_payment_methods: list[str] = Field(
        default_factory=lambda: ["CASH", "BANK_TRANSFER", "QR"], min_length=1, max_length=10
    )
    locale: Literal["ru", "kk"] | None = None
    payment_term_days: int = Field(default=0, ge=0, le=365)
    default_route_id: uuid.UUID | None = None
    preferred_delivery_time: str | None = Field(default=None, max_length=64)
    cooperation_start_date: date | None = None
    comment: str | None = Field(default=None, max_length=2000)
    step_up_pin: str | None = Field(default=None, pattern=r"^\d{4,6}$")
    credit_settings: CustomerCreditSettingsInput = Field(
        default_factory=CustomerCreditSettingsInput
    )
    locations: list[CustomerLocationCreate] = Field(min_length=1, max_length=50)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        if not 10 <= len(normalize_phone(v)) <= 24:
            raise ValueError("Phone number must contain at least 10 digits.")
        return v.strip()


class CustomerUpdate(BaseModel):
    shop_name: str | None = Field(default=None, min_length=1, max_length=200)
    legal_name: str | None = Field(default=None, max_length=250)
    contact_person: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = Field(default=None, min_length=7, max_length=32)
    whatsapp: str | None = Field(default=None, max_length=32)
    customer_group_id: uuid.UUID | None = None
    payment_type: PaymentType | None = None
    allowed_payment_methods: list[str] | None = Field(default=None, min_length=1, max_length=10)
    locale: Literal["ru", "kk"] | None = None
    payment_term_days: int | None = Field(default=None, ge=0, le=365)
    default_route_id: uuid.UUID | None = None
    preferred_delivery_time: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None
    cooperation_start_date: date | None = None
    comment: str | None = Field(default=None, max_length=2000)
    step_up_pin: str | None = Field(default=None, pattern=r"^\d{4,6}$")
    credit_settings: CustomerCreditSettingsInput | None = None

    @field_validator("phone")
    @classmethod
    def validate_optional_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not 10 <= len(normalize_phone(v)) <= 24:
            raise ValueError("Phone number must contain at least 10 digits.")
        return v.strip()


class CustomerAccessTokenSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    token_prefix: str
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    customer_group_id: uuid.UUID | None
    shop_name: str
    legal_name: str | None
    contact_person: str
    phone: str
    whatsapp: str | None
    payment_type: PaymentType
    allowed_payment_methods: list[str]
    payment_term_days: int
    price_list_id: uuid.UUID | None
    default_route_id: uuid.UUID | None
    preferred_delivery_time: str | None
    is_active: bool
    archived_at: datetime | None
    cooperation_start_date: date | None
    comment: str | None
    has_step_up_pin: bool = False
    locale: str | None = None
    locations: list[CustomerLocationResponse] = []
    credit_settings: CustomerCreditSettingsResponse | None = None
    active_token: CustomerAccessTokenSummary | None = None
    created_at: datetime
    updated_at: datetime


class IssueAccessLinkRequest(BaseModel):
    expires_in_days: int | None = Field(default=None, ge=1, le=365)


class IssueAccessLinkResponse(BaseModel):
    token_id: uuid.UUID
    token_prefix: str
    personal_url: str
    raw_token: str
    expires_at: datetime | None


class CustomerSessionExchangeRequest(BaseModel):
    token: str = Field(min_length=16, max_length=128)


class CustomerSessionResponse(BaseModel):
    customer_id: uuid.UUID
    tenant_id: uuid.UUID
    tenant_name: str
    shop_name: str
    contact_person: str
    allowed_payment_methods: list[str]
    preferred_delivery_time: str | None
    locations: list[CustomerLocationResponse]
    step_up_verified: bool = False
    csrf_token: str | None = None


class CustomerStepUpRequest(BaseModel):
    pin: str = Field(pattern=r"^\d{4,6}$")


class ImportRowPreview(BaseModel):
    row_number: int
    status: str  # "VALID" | "DUPLICATE_EXISTING" | "DUPLICATE_IN_FILE" | "ERROR"
    reason: str | None = None
    shop_name: str | None = None
    contact_person: str | None = None
    phone: str | None = None
    whatsapp: str | None = None
    address: str | None = None
    district: str | None = None
    payment_type: str = "CASH"
    payment_term_days: int = 0
    credit_limit: str = "0.00"


class ImportPreviewResponse(BaseModel):
    total_rows: int
    valid_rows: int
    duplicate_rows: int
    error_rows: int
    rows: list[ImportRowPreview]


class ImportCommitRequest(BaseModel):
    rows: list[ImportRowPreview] = Field(max_length=5000)
    skip_duplicates: bool = True


class ImportCommitResponse(BaseModel):
    created_count: int
    skipped_count: int
    created_customer_ids: list[uuid.UUID]
