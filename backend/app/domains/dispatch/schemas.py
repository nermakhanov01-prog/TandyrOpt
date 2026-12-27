from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class VehicleCreate(BaseModel):
    plate_number: str = Field(min_length=2, max_length=32)
    model: str = Field(min_length=2, max_length=120)
    capacity_kg: Decimal | None = Field(default=None, ge=0)


class VehicleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    plate_number: str
    model: str
    capacity_kg: Decimal | None
    is_active: bool


class DriverCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    phone: str = Field(min_length=6, max_length=32)
    user_id: uuid.UUID | None = None
    vehicle_id: uuid.UUID | None = None


class DriverResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    user_id: uuid.UUID | None
    full_name: str
    phone: str
    vehicle_id: uuid.UUID | None
    is_active: bool


class RouteStopInput(BaseModel):
    customer_location_id: uuid.UUID
    stop_order: int = Field(ge=1)


class RouteCreate(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=150)
    default_driver_id: uuid.UUID | None = None
    default_vehicle_id: uuid.UUID | None = None
    stops: list[RouteStopInput] = Field(default_factory=list)


class RouteStopResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    customer_location_id: uuid.UUID
    stop_order: int


class RouteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    default_driver_id: uuid.UUID | None
    default_vehicle_id: uuid.UUID | None
    is_active: bool
    stops: list[RouteStopResponse] = []


class DispatchCreate(BaseModel):
    delivery_date: date
    driver_id: uuid.UUID
    route_id: uuid.UUID | None = None
    vehicle_id: uuid.UUID | None = None
    order_ids: list[uuid.UUID] = Field(min_length=1)


class DispatchOrderSummary(BaseModel):
    dispatch_item_id: uuid.UUID
    order_id: uuid.UUID
    order_number: str
    stop_order: int
    order_status: str
    customer_id: uuid.UUID
    shop_name: str
    phone: str
    address: str
    total_amount: Decimal
    delivery_id: uuid.UUID | None = None
    delivery_status: str | None = None
    items: list[dict]


class DispatchResponse(BaseModel):
    id: uuid.UUID
    dispatch_number: str
    delivery_date: date
    route_id: uuid.UUID | None
    driver_id: uuid.UUID
    driver_name: str
    vehicle_id: uuid.UUID | None
    status: str
    loaded_at: datetime | None
    completed_at: datetime | None
    orders: list[DispatchOrderSummary]


class DeliveryItemInput(BaseModel):
    order_item_id: uuid.UUID
    delivered_qty: Decimal = Field(ge=0)


class DeliveryConfirmRequest(BaseModel):
    dispatch_id: uuid.UUID
    order_id: uuid.UUID
    status: str
    comment: str | None = Field(default=None, max_length=1000)
    items: list[DeliveryItemInput] = Field(default_factory=list)


class DeliveryItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    order_item_id: uuid.UUID
    product_id: uuid.UUID
    ordered_qty: Decimal
    delivered_qty: Decimal
    unit_price_snapshot: Decimal
    line_total: Decimal


class DeliveryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    dispatch_id: uuid.UUID
    order_id: uuid.UUID
    driver_id: uuid.UUID
    status: str
    delivered_subtotal: Decimal
    delivered_discount: Decimal
    delivered_delivery_fee: Decimal
    delivered_total: Decimal
    comment: str | None
    confirmed_at: datetime
    items: list[DeliveryItemResponse] = []
