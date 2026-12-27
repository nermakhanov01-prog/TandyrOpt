from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator

from app.domains.pricing.models import DiscountPriority, PriceSource
from app.domains.products.models import ProductUnit
from app.domains.products.schemas import quantize_money


def _fmt_money(v: Decimal | None) -> str | None:
    if v is None:
        return None
    return f"{quantize_money(v):.2f}"


def _fmt_qty(v: Decimal) -> str:
    if v == v.to_integral_value():
        return str(int(v))
    return format(v.normalize(), "f")


class VolumeDiscountTier(BaseModel):
    min_total: Decimal = Field(gt=Decimal("0"))
    percent: Decimal = Field(gt=Decimal("0"), le=Decimal("100"))

    @field_serializer("min_total", "percent")
    def serialize_dec(self, value: Decimal) -> str:
        return f"{quantize_money(value):.2f}"


class PriceListItemInput(BaseModel):
    product_id: uuid.UUID
    unit_price: Decimal = Field(ge=Decimal("0"))


class PriceListItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    price_list_id: uuid.UUID
    product_id: uuid.UUID
    unit_price: Decimal
    updated_at: datetime

    @field_serializer("unit_price")
    def serialize_price(self, value: Decimal) -> str:
        return f"{quantize_money(value):.2f}"


class PriceListCreate(BaseModel):
    code: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9\-_]*$")
    name: str = Field(min_length=1, max_length=150)
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    volume_discount_tiers: list[VolumeDiscountTier] = Field(default_factory=list)
    fixed_discount_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"))
    discount_priority: DiscountPriority = DiscountPriority.BEST_SINGLE
    delivery_fee: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"))
    free_delivery_threshold: Decimal | None = Field(default=None, ge=Decimal("0"))
    is_active: bool = True
    items: list[PriceListItemInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_dates(self) -> PriceListCreate:
        if self.valid_from and self.valid_to and self.valid_to <= self.valid_from:
            raise ValueError("valid_to must be after valid_from.")
        return self


class PriceListUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    volume_discount_tiers: list[VolumeDiscountTier] | None = None
    fixed_discount_amount: Decimal | None = Field(default=None, ge=Decimal("0"))
    discount_priority: DiscountPriority | None = None
    delivery_fee: Decimal | None = Field(default=None, ge=Decimal("0"))
    free_delivery_threshold: Decimal | None = Field(default=None, ge=Decimal("0"))
    is_active: bool | None = None


class PriceListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    code: str
    name: str
    version: int
    valid_from: datetime | None
    valid_to: datetime | None
    volume_discount_tiers: list[dict]
    fixed_discount_amount: Decimal
    discount_priority: DiscountPriority
    delivery_fee: Decimal
    free_delivery_threshold: Decimal | None
    is_active: bool
    items: list[PriceListItemResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    @field_serializer("fixed_discount_amount", "delivery_fee", "free_delivery_threshold")
    def serialize_money_fields(self, value: Decimal | None) -> str | None:
        return _fmt_money(value)


class CustomerPriceUpsert(BaseModel):
    customer_id: uuid.UUID
    product_id: uuid.UUID
    unit_price: Decimal = Field(ge=Decimal("0"))
    valid_from: datetime | None = None
    valid_to: datetime | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> CustomerPriceUpsert:
        if self.valid_from and self.valid_to and self.valid_to <= self.valid_from:
            raise ValueError("valid_to must be after valid_from.")
        return self


class CustomerPriceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    customer_id: uuid.UUID
    product_id: uuid.UUID
    unit_price: Decimal
    valid_from: datetime | None
    valid_to: datetime | None
    version: int
    updated_at: datetime

    @field_serializer("unit_price")
    def serialize_price(self, value: Decimal) -> str:
        return f"{quantize_money(value):.2f}"


class AssignPriceListRequest(BaseModel):
    price_list_id: uuid.UUID | None = None


class QuoteItemInput(BaseModel):
    product_id: uuid.UUID
    qty: Decimal = Field(gt=Decimal("0"))


class QuoteRequest(BaseModel):
    items: list[QuoteItemInput] = Field(min_length=1, max_length=200)


class QuoteLineResponse(BaseModel):
    product_id: uuid.UUID
    sku: str
    name_ru: str
    name_kk: str
    unit: ProductUnit
    qty: Decimal
    unit_price: Decimal
    base_price: Decimal
    line_total: Decimal
    price_source: PriceSource

    @field_serializer("unit_price", "base_price", "line_total")
    def serialize_money(self, value: Decimal) -> str:
        return f"{quantize_money(value):.2f}"

    @field_serializer("qty")
    def serialize_qty(self, value: Decimal) -> str:
        return _fmt_qty(value)


class QuoteResponse(BaseModel):
    id: uuid.UUID
    customer_id: uuid.UUID
    pricing_version: str
    items: list[QuoteLineResponse]
    subtotal_amount: Decimal
    discount_amount: Decimal
    discount_rule_applied: str
    delivery_fee: Decimal
    free_delivery_threshold: Decimal | None
    amount_to_free_delivery: Decimal | None
    total_amount: Decimal
    currency: str
    expires_at: datetime
    created_at: datetime

    @field_serializer(
        "subtotal_amount",
        "discount_amount",
        "delivery_fee",
        "free_delivery_threshold",
        "amount_to_free_delivery",
        "total_amount",
    )
    def serialize_money(self, value: Decimal | None) -> str | None:
        return _fmt_money(value)
