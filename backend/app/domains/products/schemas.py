from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator

from app.core.errors import AppError
from app.domains.products.models import ProductUnit, ReserveType


def quantize_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def validate_quantity_for_unit(
    qty: Decimal, unit: ProductUnit, qty_precision: int
) -> Decimal:
    """Validates a Decimal quantity against product unit rules (shared across orders/production/delivery)."""
    if qty <= 0:
        raise AppError("VALIDATION_ERROR", status_code=422, detail="Quantity must be greater than zero.")

    normalized = qty.normalize()
    exponent = normalized.as_tuple().exponent
    decimal_places = abs(exponent) if isinstance(exponent, int) and exponent < 0 else 0

    if unit in (ProductUnit.PIECE, ProductUnit.PACK):
        if decimal_places > 0:
            raise AppError("INVALID_QUANTITY_UNIT", status_code=422)
        return qty.quantize(Decimal("1"))

    if decimal_places > qty_precision:
        raise AppError("INVALID_QUANTITY_PRECISION", status_code=422)
    quantum = Decimal("1") if qty_precision == 0 else Decimal(f"0.{'0' * (qty_precision - 1)}1")
    return qty.quantize(quantum)


class ProductCategoryCreate(BaseModel):
    slug: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9\-_]*$")
    name_ru: str = Field(min_length=1, max_length=150)
    name_kk: str = Field(min_length=1, max_length=150)
    sort_order: int = 0
    is_active: bool = True


class ProductCategoryUpdate(BaseModel):
    name_ru: str | None = Field(default=None, min_length=1, max_length=150)
    name_kk: str | None = Field(default=None, min_length=1, max_length=150)
    sort_order: int | None = None
    is_active: bool | None = None


class ProductCategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    slug: str
    name_ru: str
    name_kk: str
    sort_order: int
    is_active: bool


class ProductCreate(BaseModel):
    category_id: uuid.UUID
    sku: str = Field(min_length=1, max_length=64)
    name_ru: str = Field(min_length=1, max_length=200)
    name_kk: str = Field(min_length=1, max_length=200)
    description_ru: str | None = None
    description_kk: str | None = None
    image_url: str | None = None
    unit: ProductUnit = ProductUnit.PIECE
    qty_precision: int = Field(default=0, ge=0, le=3)
    base_price: Decimal = Field(ge=Decimal("0"))
    cost_price: Decimal | None = Field(default=None, ge=Decimal("0"))
    min_order_qty: Decimal = Field(default=Decimal("1"), gt=Decimal("0"))
    qty_step: Decimal = Field(default=Decimal("1"), gt=Decimal("0"))
    default_reserve_type: ReserveType = ReserveType.FIXED
    default_reserve_value: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    is_active: bool = True
    sort_order: int = 0

    @model_validator(mode="after")
    def validate_unit_rules(self) -> ProductCreate:
        self.base_price = quantize_money(self.base_price)
        if self.cost_price is not None:
            self.cost_price = quantize_money(self.cost_price)

        if self.unit in (ProductUnit.PIECE, ProductUnit.PACK):
            if self.qty_precision != 0:
                raise ValueError("PIECE and PACK units must have qty_precision = 0.")
            if self.min_order_qty != self.min_order_qty.to_integral_value():
                raise ValueError("PIECE and PACK units require integer min_order_qty.")
            if self.qty_step != self.qty_step.to_integral_value():
                raise ValueError("PIECE and PACK units require integer qty_step.")
            if (
                self.default_reserve_type == ReserveType.FIXED
                and self.default_reserve_value != self.default_reserve_value.to_integral_value()
            ):
                raise ValueError("PIECE and PACK units require integer FIXED reserve value.")
        else:
            validate_quantity_for_unit(self.min_order_qty, self.unit, self.qty_precision)
            validate_quantity_for_unit(self.qty_step, self.unit, self.qty_precision)
        if self.default_reserve_type == ReserveType.PERCENT and self.default_reserve_value > Decimal("100"):
            raise ValueError("PERCENT reserve value cannot exceed 100.")
        return self


class ProductUpdate(BaseModel):
    category_id: uuid.UUID | None = None
    sku: str | None = Field(default=None, min_length=1, max_length=64)
    name_ru: str | None = Field(default=None, min_length=1, max_length=200)
    name_kk: str | None = Field(default=None, min_length=1, max_length=200)
    description_ru: str | None = None
    description_kk: str | None = None
    image_url: str | None = None
    unit: ProductUnit | None = None
    qty_precision: int | None = Field(default=None, ge=0, le=3)
    base_price: Decimal | None = Field(default=None, ge=Decimal("0"))
    cost_price: Decimal | None = Field(default=None, ge=Decimal("0"))
    min_order_qty: Decimal | None = Field(default=None, gt=Decimal("0"))
    qty_step: Decimal | None = Field(default=None, gt=Decimal("0"))
    default_reserve_type: ReserveType | None = None
    default_reserve_value: Decimal | None = Field(default=None, ge=Decimal("0"))
    is_active: bool | None = None
    sort_order: int | None = None


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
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
    cost_price: Decimal | None
    min_order_qty: Decimal
    qty_step: Decimal
    default_reserve_type: ReserveType
    default_reserve_value: Decimal
    is_active: bool
    archived_at: datetime | None
    sort_order: int
    created_at: datetime
    updated_at: datetime

    @field_serializer("base_price", "cost_price")
    def serialize_money(self, value: Decimal | None) -> str | None:
        if value is None:
            return None
        return f"{quantize_money(value):.2f}"

    @field_serializer("min_order_qty", "qty_step", "default_reserve_value")
    def serialize_qty(self, value: Decimal) -> str:
        if value == value.to_integral_value():
            return str(int(value))
        return format(value.normalize(), "f")
