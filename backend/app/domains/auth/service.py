from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.security import create_csrf_token, create_staff_jwt, verify_password
from app.domains.audit.service import record_audit_event
from app.domains.auth.models import TenantMembership, User
from app.domains.auth.schemas import AuthenticatedUserResponse
from app.domains.tenants.models import Tenant


async def authenticate_staff_local(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    tenant_slug: str | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> tuple[str, str, AuthenticatedUserResponse]:
    normalized_email = email.strip().lower()
    user = (
        await db.execute(select(User).where(User.email == normalized_email))
    ).scalar_one_or_none()
    if user is None or not user.password_hash or not verify_password(password, user.password_hash):
        raise AppError("INVALID_CREDENTIALS", status_code=401)
    if not user.is_active:
        raise AppError("USER_INACTIVE", status_code=403)

    membership_stmt = (
        select(TenantMembership, Tenant)
        .join(Tenant, Tenant.id == TenantMembership.tenant_id)
        .where(
            TenantMembership.user_id == user.id,
            TenantMembership.is_active.is_(True),
            Tenant.is_active.is_(True),
        )
    )
    if tenant_slug:
        membership_stmt = membership_stmt.where(Tenant.slug == tenant_slug)

    row = (await db.execute(membership_stmt.order_by(Tenant.slug))).first()
    if row is None:
        raise AppError("MEMBERSHIP_NOT_FOUND", status_code=403)

    membership, tenant = row
    access_token = create_staff_jwt(
        user_id=str(user.id),
        tenant_id=str(tenant.id),
        role=membership.role,
        email=user.email,
        session_version=user.session_version,
    )
    csrf_token = create_csrf_token(str(user.id))

    await record_audit_event(
        db,
        tenant_id=tenant.id,
        actor_user_id=user.id,
        actor_type="STAFF",
        actor_role=membership.role,
        action="auth.login.local",
        entity_type="user",
        entity_id=user.id,
        ip_address=ip_address,
        request_id=request_id,
    )
    await db.commit()

    return (
        access_token,
        csrf_token,
        AuthenticatedUserResponse(
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=membership.role,
            tenant_id=tenant.id,
            tenant_slug=tenant.slug,
            tenant_name=tenant.name,
            csrf_token=csrf_token,
        ),
    )


async def resolve_external_staff_membership(
    db: AsyncSession,
    *,
    external_subject_id: str,
    tenant_slug: str | None = None,
) -> tuple[User, TenantMembership, Tenant]:
    stmt = (
        select(User, TenantMembership, Tenant)
        .join(TenantMembership, TenantMembership.user_id == User.id)
        .join(Tenant, Tenant.id == TenantMembership.tenant_id)
        .where(
            User.external_subject_id == external_subject_id,
            User.is_active.is_(True),
            TenantMembership.is_active.is_(True),
            Tenant.is_active.is_(True),
        )
    )
    if tenant_slug:
        stmt = stmt.where(Tenant.slug == tenant_slug)

    row = (await db.execute(stmt)).first()
    if row is None:
        raise AppError("MEMBERSHIP_NOT_FOUND", status_code=403)
    return row[0], row[1], row[2]


async def get_staff_profile(
    db: AsyncSession, *, user_id: uuid.UUID, tenant_id: uuid.UUID
) -> AuthenticatedUserResponse:
    stmt = (
        select(User, TenantMembership, Tenant)
        .join(TenantMembership, TenantMembership.user_id == User.id)
        .join(Tenant, Tenant.id == TenantMembership.tenant_id)
        .where(
            User.id == user_id,
            TenantMembership.tenant_id == tenant_id,
            User.is_active.is_(True),
            TenantMembership.is_active.is_(True),
            Tenant.is_active.is_(True),
        )
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        raise AppError("UNAUTHORIZED", status_code=401)
    user, membership, tenant = row
    return AuthenticatedUserResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=membership.role,
        tenant_id=tenant.id,
        tenant_slug=tenant.slug,
        tenant_name=tenant.name,
    )
