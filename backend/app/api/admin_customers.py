from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import RequestPrincipal, require_roles
from app.core.errors import AppError
from app.domains.auth.models import Role
from app.domains.customers import import_service
from app.domains.customers import service as customer_service
from app.domains.customers.schemas import (
    CustomerCreate,
    CustomerGroupCreate,
    CustomerGroupResponse,
    CustomerLocationCreate,
    CustomerLocationResponse,
    CustomerLocationUpdate,
    CustomerResponse,
    CustomerUpdate,
    ImportCommitRequest,
    ImportCommitResponse,
    ImportPreviewResponse,
    IssueAccessLinkRequest,
    IssueAccessLinkResponse,
)

router = APIRouter(prefix="/v1/admin", tags=["admin-customers"])

READ_CUSTOMER_ROLES = (Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.ACCOUNTANT)
WRITE_CUSTOMER_ROLES = (Role.OWNER, Role.ADMIN, Role.OPERATOR)
MANAGE_LINK_ROLES = (Role.OWNER, Role.ADMIN, Role.OPERATOR)


@router.get("/customer-groups", response_model=list[CustomerGroupResponse])
async def list_customer_groups(
    principal: RequestPrincipal = Depends(require_roles(*READ_CUSTOMER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[CustomerGroupResponse]:
    rows = await customer_service.list_customer_groups(db, tenant_id=principal.tenant_id)
    return [CustomerGroupResponse.model_validate(r) for r in rows]


@router.post("/customer-groups", response_model=CustomerGroupResponse, status_code=201)
async def create_customer_group(
    payload: CustomerGroupCreate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> CustomerGroupResponse:
    row = await customer_service.create_customer_group(
        db,
        tenant_id=principal.tenant_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return CustomerGroupResponse.model_validate(row)


@router.get("/customers", response_model=list[CustomerResponse])
async def list_customers(
    search: str | None = Query(default=None, max_length=120),
    district: str | None = Query(default=None, max_length=120),
    include_archived: bool = Query(default=False),
    principal: RequestPrincipal = Depends(require_roles(*READ_CUSTOMER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[CustomerResponse]:
    return await customer_service.list_customers(
        db,
        tenant_id=principal.tenant_id,
        search=search,
        district=district,
        include_archived=include_archived,
    )


@router.get("/customers/{customer_id}", response_model=CustomerResponse)
async def get_customer(
    customer_id: uuid.UUID,
    principal: RequestPrincipal = Depends(require_roles(*READ_CUSTOMER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> CustomerResponse:
    return await customer_service.get_customer_response(
        db, tenant_id=principal.tenant_id, customer_id=customer_id
    )


@router.post("/customers", response_model=CustomerResponse, status_code=201)
async def create_customer(
    payload: CustomerCreate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_CUSTOMER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> CustomerResponse:
    return await customer_service.create_customer(
        db,
        tenant_id=principal.tenant_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )


@router.patch("/customers/{customer_id}", response_model=CustomerResponse)
async def update_customer(
    customer_id: uuid.UUID,
    payload: CustomerUpdate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_CUSTOMER_ROLES, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> CustomerResponse:
    return await customer_service.update_customer(
        db,
        tenant_id=principal.tenant_id,
        customer_id=customer_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )


@router.post(
    "/customers/{customer_id}/locations",
    response_model=CustomerLocationResponse,
    status_code=201,
)
async def add_location(
    customer_id: uuid.UUID,
    payload: CustomerLocationCreate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_CUSTOMER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> CustomerLocationResponse:
    row = await customer_service.add_customer_location(
        db,
        tenant_id=principal.tenant_id,
        customer_id=customer_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return CustomerLocationResponse.model_validate(row)


@router.patch(
    "/customers/{customer_id}/locations/{location_id}",
    response_model=CustomerLocationResponse,
)
async def update_location(
    customer_id: uuid.UUID,
    location_id: uuid.UUID,
    payload: CustomerLocationUpdate,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(*WRITE_CUSTOMER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> CustomerLocationResponse:
    row = await customer_service.update_customer_location(
        db,
        tenant_id=principal.tenant_id,
        customer_id=customer_id,
        location_id=location_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return CustomerLocationResponse.model_validate(row)


@router.post(
    "/customers/{customer_id}/access-link",
    response_model=IssueAccessLinkResponse,
    status_code=201,
)
async def issue_access_link(
    customer_id: uuid.UUID,
    request: Request,
    payload: IssueAccessLinkRequest | None = None,
    principal: RequestPrincipal = Depends(require_roles(*MANAGE_LINK_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> IssueAccessLinkResponse:
    return await customer_service.issue_customer_access_link(
        db,
        tenant_id=principal.tenant_id,
        customer_id=customer_id,
        expires_in_days=payload.expires_in_days if payload else None,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/customers/{customer_id}/access-link/revoke")
async def revoke_access_link(
    customer_id: uuid.UUID,
    request: Request,
    reason: str | None = Query(default=None, max_length=200),
    principal: RequestPrincipal = Depends(require_roles(*MANAGE_LINK_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    count = await customer_service.revoke_customer_access_links(
        db,
        tenant_id=principal.tenant_id,
        customer_id=customer_id,
        reason=reason,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
    return {"revoked_count": count}


@router.post("/customers/import/preview", response_model=ImportPreviewResponse)
async def preview_import(
    file: UploadFile = File(...),
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> ImportPreviewResponse:
    max_bytes = get_settings().max_upload_body_bytes
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise AppError("PAYLOAD_TOO_LARGE", status_code=413, detail="Uploaded file exceeds size limit.")
    return await import_service.preview_customer_import(
        db,
        tenant_id=principal.tenant_id,
        filename=file.filename or "customers.csv",
        content=content,
    )


@router.post("/customers/import/commit", response_model=ImportCommitResponse, status_code=201)
async def commit_import(
    payload: ImportCommitRequest,
    request: Request,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> ImportCommitResponse:
    return await import_service.commit_customer_import(
        db,
        tenant_id=principal.tenant_id,
        payload=payload,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        request_id=getattr(request.state, "request_id", None),
    )
