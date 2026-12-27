from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import RequestPrincipal, require_roles
from app.domains.auth.models import Role
from app.domains.returns.schemas import ReturnCreateRequest, ReturnRejectRequest, ReturnResponse
from app.domains.returns.service import (
    approve_return,
    create_return,
    list_returns,
    reject_return,
)

router = APIRouter(prefix="/v1/admin/returns", tags=["admin-returns"])


@router.get("", response_model=list[ReturnResponse])
async def list_returns_ep(
    status_filter: str | None = Query(default=None, alias="status"),
    customer_id: uuid.UUID | None = Query(default=None),
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.ACCOUNTANT)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[ReturnResponse]:
    return await list_returns(
        db, tenant_id=principal.tenant_id, status_filter=status_filter, customer_id=customer_id
    )


@router.post("", response_model=ReturnResponse, status_code=status.HTTP_201_CREATED)
async def create_return_ep(
    payload: ReturnCreateRequest,
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.DRIVER)
    ),
    db: AsyncSession = Depends(get_db),
) -> ReturnResponse:
    return await create_return(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        payload=payload,
    )


@router.post("/{return_id}/approve", response_model=ReturnResponse)
async def approve_return_ep(
    return_id: uuid.UUID,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> ReturnResponse:
    return await approve_return(
        db,
        tenant_id=principal.tenant_id,
        return_id=return_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
    )


@router.post("/{return_id}/reject", response_model=ReturnResponse)
async def reject_return_ep(
    return_id: uuid.UUID,
    payload: ReturnRejectRequest,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> ReturnResponse:
    return await reject_return(
        db,
        tenant_id=principal.tenant_id,
        return_id=return_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        reason=payload.reason,
    )
