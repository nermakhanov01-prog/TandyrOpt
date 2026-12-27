from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class ShiftCreate(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=120)
    start_time: time
    end_time: time


class ShiftResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    start_time: time
    end_time: time
    is_active: bool


class GeneratePlanRequest(BaseModel):
    delivery_date: date
    shift_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)


class BatchCreateRequest(BaseModel):
    product_id: uuid.UUID
    produced_qty: Decimal = Field(gt=0)
    defect_qty: Decimal = Field(default=Decimal("0"), ge=0)
    defect_reason: str | None = Field(default=None, max_length=500)


class ShortageAllocationLine(BaseModel):
    order_id: uuid.UUID
    order_item_id: uuid.UUID
    allocated_qty: Decimal = Field(ge=0)


class ShortageAllocationRequest(BaseModel):
    product_id: uuid.UUID
    reason: str = Field(min_length=2, max_length=500)
    allocations: list[ShortageAllocationLine] = Field(min_length=1)


class InventoryAdjustmentRequest(BaseModel):
    product_id: uuid.UUID
    delivery_date: date
    qty_delta: Decimal
    movement_type: str = Field(default="MANUAL_ADJUSTMENT")
    reason: str = Field(min_length=2, max_length=500)


class ProductionPlanItemResponse(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    product_sku: str
    product_name_ru: str
    product_name_kk: str
    unit: str
    ordered_qty: Decimal
    reserve_qty: Decimal
    planned_qty: Decimal
    produced_qty: Decimal
    defect_qty: Decimal
    good_qty: Decimal
    shortage_qty: Decimal
    surplus_qty: Decimal
    status: str


class ProductionBatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    plan_id: uuid.UUID
    product_id: uuid.UUID
    produced_qty: Decimal
    defect_qty: Decimal
    good_qty: Decimal
    defect_reason: str | None
    created_at: datetime


class ProductionPlanResponse(BaseModel):
    id: uuid.UUID
    production_date: date
    delivery_date: date
    shift_id: uuid.UUID | None
    status: str
    revision_number: int
    parent_plan_id: uuid.UUID | None
    diff_summary_json: dict | None
    notes: str | None
    linked_order_count: int
    completed_at: datetime | None
    created_at: datetime
    items: list[ProductionPlanItemResponse]
    batches: list[ProductionBatchResponse] = []


class InventoryStockResponse(BaseModel):
    product_id: uuid.UUID
    product_sku: str
    product_name_ru: str
    delivery_date: date
    available_qty: Decimal
