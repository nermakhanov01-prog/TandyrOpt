from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import RequestPrincipal, require_roles
from app.domains.auth.models import Role
from app.domains.pricing.schemas import (
    AssignPriceListRequest,
    CustomerPriceResponse,
    CustomerPriceUpsert,
    PriceListCreate,
    PriceListItemInput,
    PriceListResponse,
    PriceListUpdate,
)
from app.domains.pricing.service import (
    assign_price_list_to_customer,
    assign_price_list_to_group,
    create_price_list,
    delete_customer_price,
    list_customer_prices,
    list_price_lists,
    update_price_list,
    upsert_customer_price,
    upsert_price_list_items,
)

router = APIRouter(prefix="/v1/admin/pricing", tags=["admin-pricing"])

READ_ROLES = (Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.ACCOUNTANT)
WRITE_ROLES = (Role.OWNER, Role.ADMIN)


@router.get("/price-lists", response_model=list[PriceListResponse])
async def get_price_lists_endpoint(
    principal: RequestPrincipal = Depends(require_roles(*READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[PriceListResponse]:
    rows = await list_price_lists(db, tenant_id=principal.tenant_id)
    return [PriceListResponse.model_validate(r) for r in rows]


@router.post(
    "/price-lists",
    response_model=PriceListResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_price_list_endpoint(
    payload: PriceListCreate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> PriceListResponse:
    pl = await create_price_list(
        db,
        tenant_id=principal.tenant_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return PriceListResponse.model_validate(pl)


@router.patch("/price-lists/{price_list_id}", response_model=PriceListResponse)
async def update_price_list_endpoint(
    price_list_id: uuid.UUID,
    payload: PriceListUpdate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> PriceListResponse:
    pl = await update_price_list(
        db,
        tenant_id=principal.tenant_id,
        price_list_id=price_list_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return PriceListResponse.model_validate(pl)


@router.put("/price-lists/{price_list_id}/items", response_model=PriceListResponse)
async def upsert_price_list_items_endpoint(
    price_list_id: uuid.UUID,
    items: list[PriceListItemInput],
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> PriceListResponse:
    pl = await upsert_price_list_items(
        db,
        tenant_id=principal.tenant_id,
        price_list_id=price_list_id,
        items=items,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return PriceListResponse.model_validate(pl)


@router.get("/customer-prices", response_model=list[CustomerPriceResponse])
async def get_customer_prices_endpoint(
    customer_id: uuid.UUID | None = Query(default=None),
    principal: RequestPrincipal = Depends(require_roles(*READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[CustomerPriceResponse]:
    rows = await list_customer_prices(db, tenant_id=principal.tenant_id, customer_id=customer_id)
    return [CustomerPriceResponse.model_validate(r) for r in rows]


@router.put("/customer-prices", response_model=CustomerPriceResponse)
async def upsert_customer_price_endpoint(
    payload: CustomerPriceUpsert,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> CustomerPriceResponse:
    cp = await upsert_customer_price(
        db,
        tenant_id=principal.tenant_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return CustomerPriceResponse.model_validate(cp)


@router.delete(
    "/customer-prices/{customer_price_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_customer_price_endpoint(
    customer_price_id: uuid.UUID,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await delete_customer_price(
        db,
        tenant_id=principal.tenant_id,
        customer_price_id=customer_price_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/customers/{customer_id}/price-list")
async def assign_customer_price_list_endpoint(
    customer_id: uuid.UUID,
    payload: AssignPriceListRequest,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str | None]:
    cust = await assign_price_list_to_customer(
        db,
        tenant_id=principal.tenant_id,
        customer_id=customer_id,
        price_list_id=payload.price_list_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return {
        "customer_id": str(cust.id),
        "price_list_id": str(cust.price_list_id) if cust.price_list_id else None,
    }


@router.put("/customer-groups/{group_id}/price-list")
async def assign_group_price_list_endpoint(
    group_id: uuid.UUID,
    payload: AssignPriceListRequest,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str | None]:
    grp = await assign_price_list_to_group(
        db,
        tenant_id=principal.tenant_id,
        group_id=group_id,
        price_list_id=payload.price_list_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return {
        "group_id": str(grp.id),
        "default_price_list_id": str(grp.default_price_list_id) if grp.default_price_list_id else None,
    }
