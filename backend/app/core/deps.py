from __future__ import annotations

import uuid
from dataclasses import dataclass

import jwt
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AppError
from app.core.security import decode_local_staff_jwt, get_jwks_client, verify_csrf_token
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.auth.service import resolve_external_staff_membership
from app.domains.tenants.models import Tenant


@dataclass(frozen=True)
class RequestPrincipal:
    tenant_id: uuid.UUID
    actor_id: uuid.UUID
    role: Role
    actor_type: str  # "STAFF" | "CUSTOMER"
    email: str | None = None
    customer_id: uuid.UUID | None = None
    auth_source: str = "cookie"  # "cookie" | "bearer" | "external_jwks"


MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


async def get_current_staff_principal(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> RequestPrincipal:
    settings = get_settings()
    auth_header = request.headers.get("authorization", "")
    cookie_token = request.cookies.get(settings.staff_cookie_name)

    token: str | None = None
    auth_source = "cookie"
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        auth_source = "bearer"
    elif cookie_token:
        token = cookie_token
        auth_source = "cookie"

    if not token:
        raise AppError("UNAUTHORIZED", status_code=401)

    header = None
    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise AppError("UNAUTHORIZED", status_code=401) from exc

    alg = header.get("alg")

    # External RS256 Auth Service JWT
    if alg == "RS256" and settings.auth_mode in ("external", "hybrid"):
        try:
            claims = await get_jwks_client().verify_rs256_token(token)
        except Exception as exc:
            raise AppError("UNAUTHORIZED", status_code=401) from exc

        tenant_slug = request.headers.get("x-tenant-slug")
        user, membership, tenant = await resolve_external_staff_membership(
            db, external_subject_id=str(claims["sub"]), tenant_slug=tenant_slug
        )
        return RequestPrincipal(
            tenant_id=tenant.id,
            actor_id=user.id,
            role=Role(membership.role),
            actor_type="STAFF",
            email=user.email,
            auth_source="external_jwks",
        )

    # Local HS256 JWT
    if alg == "HS256" and settings.auth_mode in ("local", "hybrid"):
        try:
            claims = decode_local_staff_jwt(token, settings)
            user_id = uuid.UUID(str(claims["sub"]))
            tenant_id = uuid.UUID(str(claims["tid"]))
        except Exception as exc:
            raise AppError("UNAUTHORIZED", status_code=401) from exc

        if auth_source == "cookie" and request.method in MUTATING_METHODS:
            csrf_header = request.headers.get("x-csrf-token", "")
            csrf_cookie = request.cookies.get(settings.csrf_cookie_name, "")
            if (
                not csrf_header
                or csrf_header != csrf_cookie
                or not verify_csrf_token(csrf_header, str(user_id), settings)
            ):
                raise AppError("CSRF_INVALID", status_code=403)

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
        return RequestPrincipal(
            tenant_id=tenant.id,
            actor_id=user.id,
            role=Role(membership.role),
            actor_type="STAFF",
            email=user.email,
            auth_source=auth_source,
        )

    raise AppError("UNAUTHORIZED", status_code=401)


def require_roles(*allowed_roles: Role):
    allowed = set(allowed_roles)

    async def _guard(
        principal: RequestPrincipal = Depends(get_current_staff_principal),
    ) -> RequestPrincipal:
        if principal.role not in allowed:
            raise AppError("FORBIDDEN", status_code=403)
        return principal

    return _guard
