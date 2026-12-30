from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from app.core.types import PositiveQty
from app.domains.orders.models import OrderPaymentStatus, OrderSource, OrderStatus
from app.domains.pricing.models import PriceSource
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


class CustomerCatalogCategory(BaseModel):
    id: uuid.UUID
    slug: str
    name_ru: str
    name_kk: str
    sort_order: int


class CustomerCatalogProduct(BaseModel):
    id: uuid.UUID
    category_id: uuid.UUID
    sku: str
    name_ru: str
    name_kk: str
    description_ru: str | None
    description_kk: str | None
    image_url: str | None
    unit: ProductUnit
    qty_precision: int
    base_price: Decimal
    unit_price: Decimal
    price_source: PriceSource
    min_order_qty: Decimal
    qty_step: Decimal
    sort_order: int

    @field_serializer("base_price", "unit_price")
    def serialize_money(self, value: Decimal) -> str:
        return f"{quantize_money(value):.2f}"

    @field_serializer("min_order_qty", "qty_step")
    def serialize_qty(self, value: Decimal) -> str:
        return _fmt_qty(value)


class CustomerCatalogResponse(BaseModel):
    pricing_version: str
    currency: str
    timezone: str
    order_cutoff_time: str
    earliest_delivery_date: date
    available_delivery_dates: list[date]
    delivery_fee: Decimal
    free_delivery_threshold: Decimal | None
    volume_discount_tiers: list[dict]
    categories: list[CustomerCatalogCategory]
    products: list[CustomerCatalogProduct]

    @field_serializer("delivery_fee", "free_delivery_threshold")
    def serialize_money(self, value: Decimal | None) -> str | None:
        return _fmt_money(value)


class OrderItemInput(BaseModel):
    product_id: uuid.UUID
    qty: PositiveQty


class CustomerOrderCreate(BaseModel):
    customer_location_id: uuid.UUID
    delivery_date: date
    payment_method: str = Field(min_length=2, max_length=32)
    preferred_delivery_time: str | None = Field(default=None, max_length=64)
    comment: str | None = Field(default=None, max_length=1000)
    quote_id: uuid.UUID | None = None
    source: OrderSource = OrderSource.CUSTOMER_LINK
    items: list[OrderItemInput] = Field(min_length=1, max_length=200)


class CustomerOrderUpdate(BaseModel):
    customer_location_id: uuid.UUID | None = None
    delivery_date: date | None = None
    payment_method: str | None = Field(default=None, min_length=2, max_length=32)
    preferred_delivery_time: str | None = Field(default=None, max_length=64)
    comment: str | None = Field(default=None, max_length=1000)
    quote_id: uuid.UUID | None = None
    items: list[OrderItemInput] | None = Field(default=None, min_length=1, max_length=200)


class OrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    product_sku_snapshot: str
    product_name_ru_snapshot: str
    product_name_kk_snapshot: str
    unit_snapshot: ProductUnit
    ordered_qty: Decimal
    allocated_qty: Decimal | None = None
    unit_price: Decimal
    discount_amount: Decimal
    line_total: Decimal
    price_source: PriceSource

    @field_serializer("unit_price", "discount_amount", "line_total")
    def serialize_money(self, value: Decimal) -> str:
        return f"{quantize_money(value):.2f}"

    @field_serializer("ordered_qty")
    def serialize_qty(self, value: Decimal) -> str:
        return _fmt_qty(value)


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    order_number: str
    customer_id: uuid.UUID
    customer_location_id: uuid.UUID
    status: OrderStatus
    payment_status: OrderPaymentStatus
    payment_method: str
    order_business_date: date
    production_date: date
    delivery_date: date
    preferred_delivery_time: str | None
    comment: str | None
    pricing_version: str
    quote_id: uuid.UUID | None
    subtotal_amount: Decimal
    discount_amount: Decimal
    delivery_fee: Decimal
    total_amount: Decimal
    currency: str
    revision_number: int
    source: OrderSource
    can_customer_edit: bool = False
    requires_credit_approval: bool = False
    credit_warning: str | None = None
    items: list[OrderItemResponse] = Field(default_factory=list)
    submitted_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @field_serializer("subtotal_amount", "discount_amount", "delivery_fee", "total_amount")
    def serialize_money(self, value: Decimal) -> str:
        return f"{quantize_money(value):.2f}"


class PreviousOrderItemPreview(BaseModel):
    product_id: uuid.UUID
    sku: str
    name_ru: str
    name_kk: str
    qty: Decimal
    previous_unit_price: Decimal
    current_unit_price: Decimal | None
    is_available: bool
    price_changed: bool

    @field_serializer("previous_unit_price", "current_unit_price")
    def serialize_money(self, value: Decimal | None) -> str | None:
        return _fmt_money(value)

    @field_serializer("qty")
    def serialize_qty(self, value: Decimal) -> str:
        return _fmt_qty(value)


class PreviousOrderResponse(BaseModel):
    found: bool
    order_id: uuid.UUID | None = None
    order_number: str | None = None
    delivery_date: date | None = None
    customer_location_id: uuid.UUID | None = None
    payment_method: str | None = None
    items: list[PreviousOrderItemPreview] = Field(default_factory=list)
    unavailable_count: int = 0
    price_changed_count: int = 0


class AdminOrderCreate(BaseModel):
    customer_id: uuid.UUID
    customer_location_id: uuid.UUID
    delivery_date: date
    payment_method: str = Field(min_length=2, max_length=32)
    preferred_delivery_time: str | None = Field(default=None, max_length=64)
    comment: str | None = Field(default=None, max_length=1000)
    auto_confirm: bool = True
    credit_approved: bool = False
    items: list[OrderItemInput] = Field(min_length=1, max_length=200)


class AdminOrderUpdate(BaseModel):
    customer_location_id: uuid.UUID | None = None
    delivery_date: date | None = None
    payment_method: str | None = Field(default=None, min_length=2, max_length=32)
    preferred_delivery_time: str | None = Field(default=None, max_length=64)
    comment: str | None = Field(default=None, max_length=1000)
    reason: str | None = Field(default=None, max_length=500)
    route_id: uuid.UUID | None = None
    items: list[OrderItemInput] | None = Field(default=None, min_length=1, max_length=200)


class OrderTransitionRequest(BaseModel):
    to_status: OrderStatus
    reason: str | None = Field(default=None, max_length=500)


class OrderStatusHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    from_status: str | None
    to_status: str
    changed_by_user_id: uuid.UUID | None
    actor_type: str
    reason: str | None
    created_at: datetime


class OrderRevisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    revision_number: int
    is_post_cutoff: bool
    changed_by_user_id: uuid.UUID | None
    reason: str | None
    diff_payload: dict
    created_at: datetime


class AdminOrderResponse(OrderResponse):
    shop_name: str = ""
    contact_person: str = ""
    phone: str = ""
    location_label: str | None = None
    location_address: str | None = None
    is_post_cutoff_modified: bool = False
    route_id: uuid.UUID | None = None
    cancellation_reason: str | None = None
    confirmed_at: datetime | None = None


class AdminOrderDetailResponse(AdminOrderResponse):
    status_history: list[OrderStatusHistoryResponse] = Field(default_factory=list)
    revisions: list[OrderRevisionResponse] = Field(default_factory=list)


class MissingShopResponse(BaseModel):
    customer_id: uuid.UUID
    shop_name: str
    contact_person: str
    phone: str
    whatsapp: str | None
    last_order_date: date | None
    delivery_date: date
