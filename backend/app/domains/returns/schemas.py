from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.core.types import PositiveQty


class ReturnItemCreate(BaseModel):
    delivery_item_id: uuid.UUID
    returned_qty: PositiveQty
    condition: str = Field(default="STALE")


class ReturnCreateRequest(BaseModel):
    delivery_id: uuid.UUID
    return_type: str = Field(default="PRIOR_DELIVERY")
    reason: str = Field(min_length=2, max_length=1000)
    items: list[ReturnItemCreate] = Field(min_length=1, max_length=200)
    requires_financial_credit: bool = True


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
    requires_financial_credit: bool = True
    approved_at: datetime | None
    created_at: datetime
    items: list[ReturnItemResponse] = []
