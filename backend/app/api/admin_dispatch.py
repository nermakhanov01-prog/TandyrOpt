from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.deps import RequestPrincipal, require_roles
from app.core.errors import AppError
from app.domains.auth.models import Role
from app.domains.dispatch.models import Dispatch
from app.domains.dispatch.schemas import (
    DeliveryConfirmRequest,
    DeliveryResponse,
    DispatchCreate,
    DispatchResponse,
    DriverCreate,
    DriverResponse,
    DriverUpdate,
    RouteCreate,
    RouteResponse,
    VehicleCreate,
    VehicleResponse,
)
from app.domains.dispatch.service import (
    _serialize_dispatch,
    confirm_delivery,
    create_dispatch,
    create_driver,
    create_route,
    create_vehicle,
    export_load_sheet_pdf,
    get_driver_for_user,
    list_deliveries,
    list_dispatches,
    list_drivers,
    list_routes,
    list_vehicles,
    update_driver,
)

admin_router = APIRouter(prefix="/v1/admin", tags=["admin-dispatch"])
driver_router = APIRouter(prefix="/v1/driver", tags=["driver"])


@admin_router.get("/vehicles", response_model=list[VehicleResponse])
async def list_vehicles_ep(
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[VehicleResponse]:
    return [VehicleResponse.model_validate(v) for v in await list_vehicles(db, principal.tenant_id)]


@admin_router.post("/vehicles", response_model=VehicleResponse, status_code=status.HTTP_201_CREATED)
async def create_vehicle_ep(
    payload: VehicleCreate,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> VehicleResponse:
    return VehicleResponse.model_validate(await create_vehicle(db, principal.tenant_id, payload))


@admin_router.get("/drivers", response_model=list[DriverResponse])
async def list_drivers_ep(
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.ACCOUNTANT)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[DriverResponse]:
    return [DriverResponse.model_validate(d) for d in await list_drivers(db, principal.tenant_id)]


@admin_router.post("/drivers", response_model=DriverResponse, status_code=status.HTTP_201_CREATED)
async def create_driver_ep(
    payload: DriverCreate,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> DriverResponse:
    return DriverResponse.model_validate(await create_driver(db, principal.tenant_id, payload))


@admin_router.get("/routes", response_model=list[RouteResponse])
async def list_routes_ep(
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.ACCOUNTANT)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[RouteResponse]:
    return [RouteResponse.model_validate(r) for r in await list_routes(db, principal.tenant_id)]


@admin_router.post("/routes", response_model=RouteResponse, status_code=status.HTTP_201_CREATED)
async def create_route_ep(
    payload: RouteCreate,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> RouteResponse:
    return RouteResponse.model_validate(await create_route(db, principal.tenant_id, payload))


@admin_router.get("/dispatches", response_model=list[DispatchResponse])
async def list_dispatches_ep(
    delivery_date: date | None = Query(default=None),
    driver_id: uuid.UUID | None = Query(default=None),
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[DispatchResponse]:
    return await list_dispatches(
        db, tenant_id=principal.tenant_id, delivery_date=delivery_date, driver_id=driver_id
    )


@admin_router.post("/dispatches", response_model=DispatchResponse, status_code=status.HTTP_201_CREATED)
async def create_dispatch_ep(
    payload: DispatchCreate,
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> DispatchResponse:
    return await create_dispatch(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        payload=payload,
    )


@admin_router.get("/dispatches/{dispatch_id}/load-sheet.pdf")
async def load_sheet_pdf_ep(
    dispatch_id: uuid.UUID,
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.DRIVER)
    ),
    db: AsyncSession = Depends(get_db),
) -> Response:
    disp = (
        await db.execute(
            select(Dispatch)
            .options(selectinload(Dispatch.items))
            .where(Dispatch.tenant_id == principal.tenant_id, Dispatch.id == dispatch_id)
        )
    ).scalar_one_or_none()
    if disp is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Dispatch not found")
    if principal.role == Role.DRIVER:
        drv = await get_driver_for_user(db, tenant_id=principal.tenant_id, user_id=principal.actor_id)
        if disp.driver_id != drv.id:
            raise AppError("FORBIDDEN", status_code=403, detail="Not your dispatch")
    serialized = await _serialize_dispatch(db, disp)
    pdf = export_load_sheet_pdf(serialized)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{disp.dispatch_number}.pdf"'},
    )


@driver_router.get("/dispatches", response_model=list[DispatchResponse])
async def driver_list_dispatches_ep(
    delivery_date: date | None = Query(default=None),
    principal: RequestPrincipal = Depends(require_roles(Role.DRIVER)),
    db: AsyncSession = Depends(get_db),
) -> list[DispatchResponse]:
    drv = await get_driver_for_user(db, tenant_id=principal.tenant_id, user_id=principal.actor_id)
    return await list_dispatches(
        db, tenant_id=principal.tenant_id, delivery_date=delivery_date, driver_id=drv.id
    )


@driver_router.post("/deliveries", response_model=DeliveryResponse, status_code=status.HTTP_201_CREATED)
async def driver_confirm_delivery_ep(
    payload: DeliveryConfirmRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", min_length=1, max_length=128),
    principal: RequestPrincipal = Depends(
        require_roles(Role.DRIVER, Role.OWNER, Role.ADMIN)
    ),
    db: AsyncSession = Depends(get_db),
) -> DeliveryResponse:
    enforced_driver_id = None
    if principal.role == Role.DRIVER:
        drv = await get_driver_for_user(db, tenant_id=principal.tenant_id, user_id=principal.actor_id)
        enforced_driver_id = drv.id
    return await confirm_delivery(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        payload=payload,
        idempotency_key=idempotency_key,
        enforced_driver_id=enforced_driver_id,
    )


@admin_router.patch("/drivers/{driver_id}", response_model=DriverResponse)
async def update_driver_ep(
    driver_id: uuid.UUID,
    payload: DriverUpdate,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> DriverResponse:
    return DriverResponse.model_validate(await update_driver(db, principal.tenant_id, driver_id, payload))


@admin_router.get("/deliveries", response_model=list[DeliveryResponse])
async def list_deliveries_ep(
    customer_id: uuid.UUID | None = Query(default=None),
    delivery_date: date | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> list[DeliveryResponse]:
    return await list_deliveries(
        db, tenant_id=principal.tenant_id, customer_id=customer_id, delivery_date=delivery_date, limit=limit
    )


@driver_router.get("/deliveries/{delivery_id}", response_model=DeliveryResponse)
async def get_delivery_ep(
    delivery_id: uuid.UUID,
    principal: RequestPrincipal = Depends(require_roles(Role.DRIVER, Role.OWNER, Role.ADMIN, Role.OPERATOR)),
    db: AsyncSession = Depends(get_db),
) -> DeliveryResponse:
    driver_id = None
    if principal.role == Role.DRIVER:
        driver_id = (await get_driver_for_user(db, tenant_id=principal.tenant_id, user_id=principal.actor_id)).id
    rows = await list_deliveries(db, tenant_id=principal.tenant_id, delivery_id=delivery_id, driver_id=driver_id)
    if not rows:
        raise AppError("NOT_FOUND", status_code=404, detail="Delivery not found")
    return rows[0]
