from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import RequestPrincipal, require_roles
from app.domains.auth.models import Role
from app.domains.orders.admin_service import (
    create_admin_manual_order,
    edit_admin_order,
    get_admin_order_detail,
    list_admin_orders,
    list_missing_shops_for_date,
    transition_admin_order,
)
from app.domains.orders.export_service import export_orders_pdf, export_orders_xlsx
from app.domains.orders.models import OrderStatus
from app.domains.orders.schemas import (
    AdminOrderCreate,
    AdminOrderDetailResponse,
    AdminOrderResponse,
    AdminOrderUpdate,
    MissingShopResponse,
    OrderTransitionRequest,
)
from app.domains.orders.service import compute_delivery_schedule
from app.domains.tenants.models import Tenant, TenantSettings

router = APIRouter(prefix="/v1/admin/orders", tags=["admin-orders"])

READ_ROLES = (Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.BAKER, Role.ACCOUNTANT)
WRITE_ROLES = (Role.OWNER, Role.ADMIN, Role.OPERATOR)


@router.get("", response_model=list[AdminOrderResponse])
async def list_orders_endpoint(
    delivery_date: date | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    order_status: OrderStatus | None = Query(default=None, alias="status"),
    customer_id: uuid.UUID | None = Query(default=None),
    route_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    principal: RequestPrincipal = Depends(require_roles(*READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[AdminOrderResponse]:
    return await list_admin_orders(
        db,
        tenant_id=principal.tenant_id,
        delivery_date=delivery_date,
        date_from=date_from,
        date_to=date_to,
        status=order_status,
        customer_id=customer_id,
        route_id=route_id,
        search=search,
        limit=limit,
    )


@router.get("/missing-shops", response_model=list[MissingShopResponse])
async def list_missing_shops_endpoint(
    delivery_date: date | None = Query(default=None),
    principal: RequestPrincipal = Depends(require_roles(*READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[MissingShopResponse]:
    target = delivery_date
    if target is None:
        settings = (
            await db.execute(
                select(TenantSettings).where(TenantSettings.tenant_id == principal.tenant_id)
            )
        ).scalar_one_or_none()
        _, target, _, _, _ = compute_delivery_schedule(settings)
    return await list_missing_shops_for_date(
        db, tenant_id=principal.tenant_id, delivery_date=target
    )


@router.get("/export/xlsx")
async def export_orders_xlsx_endpoint(
    delivery_date: date | None = Query(default=None),
    order_status: OrderStatus | None = Query(default=None, alias="status"),
    principal: RequestPrincipal = Depends(require_roles(*READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    orders = await list_admin_orders(
        db,
        tenant_id=principal.tenant_id,
        delivery_date=delivery_date,
        status=order_status,
        limit=500,
    )
    content = export_orders_xlsx(orders)
    filename = f"orders_{delivery_date.isoformat() if delivery_date else 'all'}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/export/pdf")
async def export_orders_pdf_endpoint(
    delivery_date: date | None = Query(default=None),
    order_status: OrderStatus | None = Query(default=None, alias="status"),
    principal: RequestPrincipal = Depends(require_roles(*READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    orders = await list_admin_orders(
        db,
        tenant_id=principal.tenant_id,
        delivery_date=delivery_date,
        status=order_status,
        limit=500,
    )
    tenant = (
        await db.execute(select(Tenant).where(Tenant.id == principal.tenant_id))
    ).scalar_one_or_none()
    content = export_orders_pdf(
        orders,
        tenant_name=tenant.name if tenant else "HAN-NAN",
        delivery_date=delivery_date,
    )
    filename = f"orders_{delivery_date.isoformat() if delivery_date else 'all'}.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{order_id}", response_model=AdminOrderDetailResponse)
async def get_order_detail_endpoint(
    order_id: uuid.UUID,
    principal: RequestPrincipal = Depends(require_roles(*READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> AdminOrderDetailResponse:
    return await get_admin_order_detail(
        db, tenant_id=principal.tenant_id, order_id=order_id
    )


@router.post("", response_model=AdminOrderDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_manual_order_endpoint(
    payload: AdminOrderCreate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> AdminOrderDetailResponse:
    return await create_admin_manual_order(
        db,
        tenant_id=principal.tenant_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role,
        request_id=getattr(request.state, "request_id", None),
    )


@router.patch("/{order_id}", response_model=AdminOrderDetailResponse)
async def edit_order_endpoint(
    order_id: uuid.UUID,
    payload: AdminOrderUpdate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> AdminOrderDetailResponse:
    return await edit_admin_order(
        db,
        tenant_id=principal.tenant_id,
        order_id=order_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role,
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/{order_id}/transition", response_model=AdminOrderDetailResponse)
async def transition_order_endpoint(
    order_id: uuid.UUID,
    payload: OrderTransitionRequest,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.BAKER, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> AdminOrderDetailResponse:
    return await transition_admin_order(
        db,
        tenant_id=principal.tenant_id,
        order_id=order_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role,
        request_id=getattr(request.state, "request_id", None),
    )
