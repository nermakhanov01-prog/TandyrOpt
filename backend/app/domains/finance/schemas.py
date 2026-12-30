from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.types import NonNegativeMoney, PositiveMoney


class ExplicitAllocationInput(BaseModel):
    charge_ledger_entry_id: uuid.UUID
    allocated_amount: PositiveMoney


class PaymentCreateRequest(BaseModel):
    customer_id: uuid.UUID
    order_id: uuid.UUID | None = None
    method: str
    amount: PositiveMoney
    payment_date: date | None = None
    reference_code: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=1000)
    auto_confirm: bool = False
    allocation_mode: Literal["FIFO", "EXPLICIT"] = "FIFO"
    explicit_allocations: list[ExplicitAllocationInput] = Field(default_factory=list, max_length=200)


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    payment_number: str
    customer_id: uuid.UUID
    order_id: uuid.UUID | None
    method: str
    status: str
    amount: Decimal
    currency: str
    payment_date: date
    reference_code: str | None
    notes: str | None
    rejection_reason: str | None = None
    confirmed_at: datetime | None
    created_at: datetime


class LedgerEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    customer_id: uuid.UUID
    entry_seq: int
    operation_type: str
    amount_signed: Decimal
    balance_after: Decimal
    currency: str
    effective_date: date
    due_date: date | None
    order_id: uuid.UUID | None
    delivery_id: uuid.UUID | None
    return_id: uuid.UUID | None
    payment_id: uuid.UUID | None
    reversed_entry_id: uuid.UUID | None
    reason: str
    created_at: datetime


class ManualAdjustmentRequest(BaseModel):
    customer_id: uuid.UUID
    operation_type: str
    amount: PositiveMoney
    direction: Literal["DEBIT", "CREDIT"] | None = None
    effective_date: date | None = None
    reason: str = Field(min_length=3, max_length=1000)


class ReverseEntryRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


class DriverCashCollectRequest(BaseModel):
    driver_id: uuid.UUID | None = None
    dispatch_id: uuid.UUID | None = None
    customer_id: uuid.UUID
    order_id: uuid.UUID | None = None
    amount: PositiveMoney
    notes: str | None = Field(default=None, max_length=1000)


class CashCollectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    driver_id: uuid.UUID
    dispatch_id: uuid.UUID | None
    customer_id: uuid.UUID
    order_id: uuid.UUID | None
    payment_id: uuid.UUID
    handover_id: uuid.UUID | None
    amount: Decimal
    status: str
    collected_at: datetime


class CashHandoverRequest(BaseModel):
    driver_id: uuid.UUID
    actual_amount: NonNegativeMoney
    notes: str | None = Field(default=None, max_length=1000)


class CashHandoverResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    driver_id: uuid.UUID
    expected_amount: Decimal
    actual_amount: Decimal
    discrepancy_amount: Decimal
    notes: str | None
    handed_over_at: datetime


class CustomerBalanceResponse(BaseModel):
    customer_id: uuid.UUID
    balance: Decimal
    currency: str = "KZT"
    entry_count: int
