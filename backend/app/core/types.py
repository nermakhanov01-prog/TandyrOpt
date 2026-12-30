from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from pydantic import Field

MAX_MONEY = Decimal("999999999.99")
MAX_QTY = Decimal("1000000")

PositiveMoney = Annotated[Decimal, Field(ge=Decimal("0.01"), le=MAX_MONEY, decimal_places=2)]
NonNegativeMoney = Annotated[Decimal, Field(ge=Decimal("0"), le=MAX_MONEY, decimal_places=2)]
PositiveQty = Annotated[Decimal, Field(gt=Decimal("0"), le=MAX_QTY, decimal_places=3)]
NonNegativeQty = Annotated[Decimal, Field(ge=Decimal("0"), le=MAX_QTY, decimal_places=3)]


def reject_nulls(model, updates: dict) -> dict:
    """Drop or reject explicit nulls for NOT NULL columns in partial updates."""
    from app.core.errors import AppError

    columns = model.__table__.columns
    for key, value in updates.items():
        if value is None and key in columns and not columns[key].nullable:
            raise AppError("VALIDATION_ERROR", status_code=422, detail=f"{key} cannot be null")
    return updates
