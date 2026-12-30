from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import RequestPrincipal, require_roles
from app.domains.auth.models import Role
from app.domains.products import service as product_service
from app.domains.products.schemas import (
    ProductCategoryCreate,
    ProductCategoryResponse,
    ProductCategoryUpdate,
    ProductCreate,
    ProductResponse,
    ProductUpdate,
)

router = APIRouter(prefix="/v1/admin", tags=["admin-products"])

READ_CATALOG_ROLES = (
    Role.OWNER,
    Role.ADMIN,
    Role.OPERATOR,
    Role.BAKER,
    Role.DRIVER,
    Role.ACCOUNTANT,
)
WRITE_CATALOG_ROLES = (Role.OWNER, Role.ADMIN)
COST_ROLES = (Role.OWNER, Role.ADMIN, Role.ACCOUNTANT)


def _product_view(row, principal: RequestPrincipal) -> ProductResponse:
    resp = ProductResponse.model_validate(row)
    if principal.role not in COST_ROLES:
        resp.cost_price = None
    return resp


@router.get("/product-categories", response_model=list[ProductCategoryResponse])
async def list_categories(
    include_inactive: bool = Query(default=False),
    principal: RequestPrincipal = Depends(require_roles(*READ_CATALOG_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[ProductCategoryResponse]:
    rows = await product_service.list_categories(
        db, tenant_id=principal.tenant_id, include_inactive=include_inactive
    )
    return [ProductCategoryResponse.model_validate(r) for r in rows]


@router.post("/product-categories", response_model=ProductCategoryResponse, status_code=201)
async def create_category(
    payload: ProductCategoryCreate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_CATALOG_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> ProductCategoryResponse:
    row = await product_service.create_category(
        db,
        tenant_id=principal.tenant_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return ProductCategoryResponse.model_validate(row)


@router.patch("/product-categories/{category_id}", response_model=ProductCategoryResponse)
async def update_category(
    category_id: uuid.UUID,
    payload: ProductCategoryUpdate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_CATALOG_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> ProductCategoryResponse:
    row = await product_service.update_category(
        db,
        tenant_id=principal.tenant_id,
        category_id=category_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return ProductCategoryResponse.model_validate(row)


@router.get("/products", response_model=list[ProductResponse])
async def list_products(
    category_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    include_archived: bool = Query(default=False),
    principal: RequestPrincipal = Depends(require_roles(*READ_CATALOG_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[ProductResponse]:
    rows = await product_service.list_products(
        db,
        tenant_id=principal.tenant_id,
        category_id=category_id,
        search=search,
        include_archived=include_archived,
    )
    return [_product_view(r, principal) for r in rows]


@router.get("/products/{product_id}", response_model=ProductResponse)
async def get_product(
    product_id: uuid.UUID,
    principal: RequestPrincipal = Depends(require_roles(*READ_CATALOG_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> ProductResponse:
    row = await product_service.get_product(
        db, tenant_id=principal.tenant_id, product_id=product_id
    )
    return _product_view(row, principal)


@router.post("/products", response_model=ProductResponse, status_code=201)
async def create_product(
    payload: ProductCreate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_CATALOG_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> ProductResponse:
    row = await product_service.create_product(
        db,
        tenant_id=principal.tenant_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return ProductResponse.model_validate(row)


@router.patch("/products/{product_id}", response_model=ProductResponse)
async def update_product(
    product_id: uuid.UUID,
    payload: ProductUpdate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_CATALOG_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> ProductResponse:
    row = await product_service.update_product(
        db,
        tenant_id=principal.tenant_id,
        product_id=product_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return ProductResponse.model_validate(row)


@router.post("/products/{product_id}/archive", response_model=ProductResponse)
async def archive_product(
    product_id: uuid.UUID,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_CATALOG_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> ProductResponse:
    row = await product_service.archive_product(
        db,
        tenant_id=principal.tenant_id,
        product_id=product_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return ProductResponse.model_validate(row)
