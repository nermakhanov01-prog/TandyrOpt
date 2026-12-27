from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import RequestPrincipal, require_roles
from app.domains.auth.models import Role
from app.domains.production.schemas import (
    BatchCreateRequest,
    GeneratePlanRequest,
    InventoryAdjustmentRequest,
    InventoryStockResponse,
    ProductionPlanResponse,
    ShiftCreate,
    ShiftResponse,
    ShortageAllocationRequest,
)
from app.domains.production.service import (
    allocate_shortage,
    complete_plan,
    create_inventory_adjustment,
    create_shift,
    export_production_sheet_pdf,
    generate_or_revise_plan,
    get_available_stock,
    get_plan,
    list_plans,
    list_shifts,
    record_batch,
)

router = APIRouter(prefix="/v1/admin/production", tags=["admin-production"])


@router.get("/shifts", response_model=list[ShiftResponse])
async def list_shifts_endpoint(
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.BAKER)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[ShiftResponse]:
    rows = await list_shifts(db, principal.tenant_id)
    return [ShiftResponse.model_validate(r) for r in rows]


@router.post(
    "/shifts",
    response_model=ShiftResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_shift_endpoint(
    payload: ShiftCreate,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> ShiftResponse:
    return ShiftResponse.model_validate(await create_shift(db, principal.tenant_id, payload))


@router.get("/plans", response_model=list[ProductionPlanResponse])
async def list_plans_endpoint(
    delivery_date: date | None = Query(default=None),
    include_superseded: bool = Query(default=False),
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.BAKER)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[ProductionPlanResponse]:
    return await list_plans(
        db,
        tenant_id=principal.tenant_id,
        delivery_date=delivery_date,
        include_superseded=include_superseded,
    )


@router.post(
    "/plans/generate",
    response_model=ProductionPlanResponse,
    status_code=status.HTTP_201_CREATED,
)
async def generate_plan_endpoint(
    payload: GeneratePlanRequest,
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> ProductionPlanResponse:
    return await generate_or_revise_plan(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        payload=payload,
    )


@router.get("/plans/{plan_id}", response_model=ProductionPlanResponse)
async def get_plan_endpoint(
    plan_id: uuid.UUID,
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.BAKER)
    ),
    db: AsyncSession = Depends(get_db),
) -> ProductionPlanResponse:
    return await get_plan(db, tenant_id=principal.tenant_id, plan_id=plan_id)


@router.get("/plans/{plan_id}/sheet.pdf")
async def export_plan_pdf_endpoint(
    plan_id: uuid.UUID,
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.BAKER)
    ),
    db: AsyncSession = Depends(get_db),
) -> Response:
    plan = await get_plan(db, tenant_id=principal.tenant_id, plan_id=plan_id)
    pdf = export_production_sheet_pdf(plan)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="production-{plan.delivery_date.isoformat()}-r{plan.revision_number}.pdf"'
        },
    )


@router.post(
    "/plans/{plan_id}/batches",
    response_model=ProductionPlanResponse,
    status_code=status.HTTP_201_CREATED,
)
async def record_batch_endpoint(
    plan_id: uuid.UUID,
    payload: BatchCreateRequest,
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.BAKER)
    ),
    db: AsyncSession = Depends(get_db),
) -> ProductionPlanResponse:
    return await record_batch(
        db,
        tenant_id=principal.tenant_id,
        plan_id=plan_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        payload=payload,
    )


@router.post(
    "/plans/{plan_id}/allocate-shortage",
    response_model=ProductionPlanResponse,
)
async def allocate_shortage_endpoint(
    plan_id: uuid.UUID,
    payload: ShortageAllocationRequest,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> ProductionPlanResponse:
    return await allocate_shortage(
        db,
        tenant_id=principal.tenant_id,
        plan_id=plan_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        payload=payload,
    )


@router.post(
    "/plans/{plan_id}/complete",
    response_model=ProductionPlanResponse,
)
async def complete_plan_endpoint(
    plan_id: uuid.UUID,
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.BAKER)
    ),
    db: AsyncSession = Depends(get_db),
) -> ProductionPlanResponse:
    return await complete_plan(
        db,
        tenant_id=principal.tenant_id,
        plan_id=plan_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
    )


@router.get("/stock", response_model=list[InventoryStockResponse])
async def get_stock_endpoint(
    delivery_date: date = Query(...),
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.BAKER)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[InventoryStockResponse]:
    return await get_available_stock(db, tenant_id=principal.tenant_id, delivery_date=delivery_date)


@router.post(
    "/stock/adjust",
    status_code=status.HTTP_201_CREATED,
)
async def adjust_stock_endpoint(
    payload: InventoryAdjustmentRequest,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mv = await create_inventory_adjustment(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        payload=payload,
    )
    return {"id": str(mv.id), "qty_delta": str(mv.qty_delta)}
