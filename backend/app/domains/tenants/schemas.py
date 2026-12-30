from __future__ import annotations

import uuid
from datetime import time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.types import NonNegativeMoney


class TenantSettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tenant_id: uuid.UUID
    tenant_slug: str
    tenant_name: str
    default_currency: str
    timezone: str
    order_cutoff_time: time
    cutoff_lead_days: int
    default_credit_policy: Literal["WARN_ONLY", "REQUIRE_MANAGER_APPROVAL", "BLOCK_ORDER"]
    default_delivery_fee: Decimal
    free_delivery_threshold: Decimal | None
    allow_operator_post_cutoff_edit: bool
    auto_confirm_cashier_cash: bool = False
    default_locale: Literal["ru", "kk"]
    brand_theme: dict | None


class TenantSettingsUpdate(BaseModel):
    timezone: str | None = Field(default=None, min_length=3, max_length=64)
    order_cutoff_time: time | None = None
    cutoff_lead_days: int | None = Field(default=None, ge=0, le=7)
    default_credit_policy: Literal["WARN_ONLY", "REQUIRE_MANAGER_APPROVAL", "BLOCK_ORDER"] | None = None
    default_delivery_fee: NonNegativeMoney | None = None
    free_delivery_threshold: NonNegativeMoney | None = None
    allow_operator_post_cutoff_edit: bool | None = None
    auto_confirm_cashier_cash: bool | None = None
    default_locale: Literal["ru", "kk"] | None = None
    brand_theme: dict | None = None
