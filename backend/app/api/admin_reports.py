from __future__ import annotations

import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import RequestPrincipal, require_roles
from app.core.errors import AppError
from app.core.security import hash_password
from app.domains.audit.models import AuditLog
from app.domains.audit.service import record_audit_event
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.reports.service import (
    REPORT_CODES,
    export_report_csv,
    export_report_pdf,
    export_report_xlsx,
    get_owner_dashboard,
    run_report,
)

router = APIRouter(prefix="/v1/admin", tags=["admin-reports-staff-audit"])


class StaffCreateRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=8, max_length=128)
    role: Role


class StaffMemberResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    actor_type: str
    actor_role: str | None
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    reason: str | None
    created_at: datetime


@router.get("/dashboard")
async def owner_dashboard_ep(
    target_date: date | None = Query(default=None),
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await get_owner_dashboard(db, tenant_id=principal.tenant_id, target_date=target_date)


@router.get("/reports")
async def list_reports_catalog_ep(
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT, Role.OPERATOR)
    ),
) -> list[str]:
    return list(REPORT_CODES)


@router.get("/reports/{report_code}")
async def run_report_ep(
    report_code: str,
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    customer_id: uuid.UUID | None = Query(default=None),
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await run_report(
        db,
        tenant_id=principal.tenant_id,
        report_code=report_code,
        date_from=date_from,
        date_to=date_to,
        customer_id=customer_id,
    )


@router.get("/reports/{report_code}/export/{fmt}")
async def export_report_ep(
    report_code: str,
    fmt: str,
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    customer_id: uuid.UUID | None = Query(default=None),
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> Response:
    report = await run_report(
        db,
        tenant_id=principal.tenant_id,
        report_code=report_code,
        date_from=date_from,
        date_to=date_to,
        customer_id=customer_id,
    )
    fmt_low = fmt.lower()
    if fmt_low == "xlsx":
        return Response(
            content=export_report_xlsx(report),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{report_code}.xlsx"'},
        )
    if fmt_low == "csv":
        return Response(
            content=export_report_csv(report),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{report_code}.csv"'},
        )
    if fmt_low == "pdf":
        return Response(
            content=export_report_pdf(report),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{report_code}.pdf"'},
        )
    raise AppError("UNSUPPORTED_FORMAT", status_code=422, detail="Use xlsx, pdf, or csv")


@router.get("/staff", response_model=list[StaffMemberResponse])
async def list_staff_ep(
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> list[StaffMemberResponse]:
    rows = (
        await db.execute(
            select(TenantMembership, User)
            .join(User, User.id == TenantMembership.user_id)
            .where(TenantMembership.tenant_id == principal.tenant_id)
            .order_by(User.full_name.asc())
        )
    ).all()
    return [
        StaffMemberResponse(
            user_id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=tm.role,
            is_active=u.is_active and tm.is_active,
        )
        for tm, u in rows
    ]


@router.post("/staff", response_model=StaffMemberResponse, status_code=status.HTTP_201_CREATED)
async def create_staff_ep(
    payload: StaffCreateRequest,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> StaffMemberResponse:
    existing = (
        await db.execute(select(User).where(User.email == payload.email.lower()))
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError("EMAIL_EXISTS", status_code=409, detail="User with this email already exists")

    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        is_active=True,
    )
    db.add(user)
    await db.flush()
    tm = TenantMembership(
        tenant_id=principal.tenant_id,
        user_id=user.id,
        role=payload.role.value,
        is_active=True,
    )
    db.add(tm)
    await record_audit_event(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.actor_id,
        actor_type="STAFF",
        actor_role=principal.role.value,
        action="STAFF_CREATED",
        entity_type="user",
        entity_id=user.id,
        after_state={"email": user.email, "role": payload.role.value},
    )
    await db.commit()
    return StaffMemberResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=tm.role,
        is_active=True,
    )


@router.get("/audit", response_model=list[AuditLogResponse])
async def list_audit_ep(
    limit: int = Query(default=100, ge=1, le=500),
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> list[AuditLogResponse]:
    rows = (
        await db.execute(
            select(AuditLog)
            .where(AuditLog.tenant_id == principal.tenant_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [AuditLogResponse.model_validate(r) for r in rows]
