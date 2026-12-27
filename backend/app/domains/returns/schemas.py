from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class ReturnItemCreate(BaseModel):
    delivery_item_id: uuid.UUID
    returned_qty: Decimal = Field(gt=0)
    condition: str = Field(default="STALE")


class ReturnCreateRequest(BaseModel):
    delivery_id: uuid.UUID
    return_type: str = Field(default="PRIOR_DELIVERY")
    reason: str = Field(min_length=2, max_length=1000)
    items: list[ReturnItemCreate] = Field(min_length=1)


class ReturnRejectRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=1000)


class ReturnItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    delivery_item_id: uuid.UUID
    product_id: uuid.UUID
    returned_qty: Decimal
    unit_price_snapshot: Decimal
    line_credit_amount: Decimal
    condition: str


class ReturnResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    return_number: str
    customer_id: uuid.UUID
    delivery_id: uuid.UUID
    order_id: uuid.UUID
    return_type: str
    status: str
    reason: str
    rejection_reason: str | None
    total_credit_amount: Decimal
    approved_at: datetime | None
    created_at: datetime
    items: list[ReturnItemResponse] = []
