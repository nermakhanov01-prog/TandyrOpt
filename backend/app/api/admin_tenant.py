from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import RequestPrincipal, require_roles
from app.domains.auth.models import Role
from app.domains.tenants import service as tenant_service
from app.domains.tenants.schemas import TenantSettingsResponse, TenantSettingsUpdate

router = APIRouter(prefix="/v1/admin", tags=["admin-tenant"])


@router.get("/settings", response_model=TenantSettingsResponse)
async def get_settings(
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.ACCOUNTANT)
    ),
    db: AsyncSession = Depends(get_db),
) -> TenantSettingsResponse:
    return await tenant_service.get_tenant_settings(db, principal.tenant_id)


@router.patch("/settings", response_model=TenantSettingsResponse)
async def patch_settings(
    payload: TenantSettingsUpdate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER)),
    db: AsyncSession = Depends(get_db),
) -> TenantSettingsResponse:
    return await tenant_service.update_tenant_settings(
        db,
        tenant_id=principal.tenant_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
