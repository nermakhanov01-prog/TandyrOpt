from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import CustomerPrincipal, get_current_customer_principal
from app.domains.orders.schemas import (
    CustomerCatalogResponse,
    CustomerOrderCreate,
    CustomerOrderUpdate,
    OrderResponse,
    PreviousOrderResponse,
)
from app.domains.orders.service import (
    create_customer_order,
    get_customer_catalog,
    get_customer_previous_order,
    list_customer_orders,
    update_customer_order,
)
from app.domains.pricing.schemas import QuoteRequest, QuoteResponse
from app.domains.pricing.service import create_customer_quote

router = APIRouter(prefix="/v1/customer", tags=["customer-orders"])


@router.get("/catalog", response_model=CustomerCatalogResponse)
async def get_catalog_endpoint(
    principal: CustomerPrincipal = Depends(get_current_customer_principal),
    db: AsyncSession = Depends(get_db),
) -> CustomerCatalogResponse:
    return await get_customer_catalog(
        db, tenant_id=principal.tenant_id, customer_id=principal.customer_id
    )


@router.post("/quotes", response_model=QuoteResponse)
async def create_quote_endpoint(
    payload: QuoteRequest,
    principal: CustomerPrincipal = Depends(get_current_customer_principal),
    db: AsyncSession = Depends(get_db),
) -> QuoteResponse:
    return await create_customer_quote(
        db,
        tenant_id=principal.tenant_id,
        customer_id=principal.customer_id,
        payload=payload,
    )


@router.get("/previous-order", response_model=PreviousOrderResponse)
async def get_previous_order_endpoint(
    principal: CustomerPrincipal = Depends(get_current_customer_principal),
    db: AsyncSession = Depends(get_db),
) -> PreviousOrderResponse:
    return await get_customer_previous_order(
        db, tenant_id=principal.tenant_id, customer_id=principal.customer_id
    )


@router.get("/orders", response_model=list[OrderResponse])
async def list_orders_endpoint(
    limit: int = Query(default=30, ge=1, le=100),
    principal: CustomerPrincipal = Depends(get_current_customer_principal),
    db: AsyncSession = Depends(get_db),
) -> list[OrderResponse]:
    return await list_customer_orders(
        db,
        tenant_id=principal.tenant_id,
        customer_id=principal.customer_id,
        limit=limit,
    )


@router.post("/orders", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def create_order_endpoint(
    payload: CustomerOrderCreate,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    principal: CustomerPrincipal = Depends(get_current_customer_principal),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    return await create_customer_order(
        db,
        tenant_id=principal.tenant_id,
        customer_id=principal.customer_id,
        payload=payload,
        idempotency_key=idempotency_key.strip() if idempotency_key else None,
        request_id=getattr(request.state, "request_id", None),
    )


@router.patch("/orders/{order_id}", response_model=OrderResponse)
async def update_order_endpoint(
    order_id: uuid.UUID,
    payload: CustomerOrderUpdate,
    request: Request,
    principal: CustomerPrincipal = Depends(get_current_customer_principal),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    return await update_customer_order(
        db,
        tenant_id=principal.tenant_id,
        customer_id=principal.customer_id,
        order_id=order_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
    )
