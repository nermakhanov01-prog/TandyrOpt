from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import RequestPrincipal, get_current_staff_principal
from app.core.errors import AppError
from app.core.middleware import client_ip
from app.core.security import create_csrf_token, create_staff_jwt, decode_local_staff_jwt, verify_csrf_token
from app.domains.auth.models import TenantMembership, User
from app.domains.auth.schemas import AuthenticatedUserResponse, LoginRequest
from app.domains.auth.service import authenticate_staff_local, get_staff_profile
from app.domains.tenants.models import Tenant

router = APIRouter(prefix="/v1/auth", tags=["auth"])


def _set_session(response: Response, *, user: User, tenant_id: uuid.UUID, role: str, csrf: str) -> None:
    settings = get_settings()
    common = {"secure": settings.cookie_secure, "samesite": settings.cookie_samesite, "path": "/"}
    claims = {
        "user_id": str(user.id),
        "tenant_id": str(tenant_id),
        "role": role,
        "email": user.email,
        "session_version": user.session_version,
    }
    refresh_age = settings.refresh_token_expire_days * 86400
    response.set_cookie(
        key=settings.staff_cookie_name, value=create_staff_jwt(**claims), httponly=True,
        max_age=settings.access_token_expire_minutes * 60, **common,
    )
    response.set_cookie(
        key=settings.staff_refresh_cookie_name, value=create_staff_jwt(**claims, refresh=True), httponly=True,
        max_age=refresh_age, **common,
    )
    response.set_cookie(
        key=settings.staff_csrf_cookie_name, value=csrf, httponly=False, max_age=refresh_age, **common,
    )


@router.post("/login", response_model=AuthenticatedUserResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthenticatedUserResponse:
    settings = get_settings()
    if settings.auth_mode == "external":
        raise AppError("FORBIDDEN", status_code=403, detail="Local login is disabled")
    _, csrf_token, profile = await authenticate_staff_local(
        db,
        email=payload.email,
        password=payload.password,
        tenant_slug=payload.tenant_slug,
        ip_address=client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    user = (await db.execute(select(User).where(User.id == profile.user_id))).scalar_one()
    _set_session(response, user=user, tenant_id=profile.tenant_id, role=profile.role, csrf=csrf_token)
    return profile


@router.post("/refresh", response_model=AuthenticatedUserResponse)
async def refresh(request: Request, response: Response, db: AsyncSession = Depends(get_db)) -> AuthenticatedUserResponse:
    settings = get_settings()
    token = request.cookies.get(settings.staff_refresh_cookie_name)
    if not token or settings.auth_mode == "external":
        raise AppError("UNAUTHORIZED", status_code=401)
    try:
        claims = decode_local_staff_jwt(token, settings, refresh=True)
        user_id, tenant_id = uuid.UUID(claims["sub"]), uuid.UUID(claims["tid"])
    except Exception as exc:
        raise AppError("UNAUTHORIZED", status_code=401) from exc
    csrf = request.headers.get("x-csrf-token", "")
    if not csrf or csrf != request.cookies.get(settings.staff_csrf_cookie_name, "") or not verify_csrf_token(
        csrf, str(user_id), settings
    ):
        raise AppError("CSRF_INVALID", status_code=403)
    row = (
        await db.execute(
            select(User, TenantMembership)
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
    ).first()
    if row is None or int(claims.get("sv", 0)) != row[0].session_version:
        raise AppError("UNAUTHORIZED", status_code=401)
    user, membership = row
    _set_session(response, user=user, tenant_id=tenant_id, role=membership.role, csrf=csrf)
    profile = await get_staff_profile(db, user_id=user_id, tenant_id=tenant_id)
    profile.csrf_token = csrf
    return profile


@router.post("/logout")
async def logout(
    response: Response,
    principal: RequestPrincipal = Depends(get_current_staff_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    settings = get_settings()
    user = (await db.execute(select(User).where(User.id == principal.actor_id).with_for_update())).scalar_one()
    user.session_version += 1
    await db.commit()
    for name in (settings.staff_cookie_name, settings.staff_refresh_cookie_name, settings.staff_csrf_cookie_name):
        response.delete_cookie(name, path="/")
    return {"status": "logged_out"}


@router.get("/me", response_model=AuthenticatedUserResponse)
async def me(
    request: Request,
    response: Response,
    principal: RequestPrincipal = Depends(get_current_staff_principal),
    db: AsyncSession = Depends(get_db),
) -> AuthenticatedUserResponse:
    settings = get_settings()
    profile = await get_staff_profile(
        db, user_id=principal.actor_id, tenant_id=principal.tenant_id
    )
    existing_csrf = request.cookies.get(settings.staff_csrf_cookie_name, "")
    if existing_csrf and verify_csrf_token(existing_csrf, str(principal.actor_id), settings):
        csrf_token = existing_csrf
    else:
        csrf_token = create_csrf_token(str(principal.actor_id), settings)
        response.set_cookie(
            key=settings.staff_csrf_cookie_name,
            value=csrf_token,
            httponly=False,
            secure=settings.cookie_secure,
            samesite=settings.cookie_samesite,
            max_age=settings.refresh_token_expire_days * 86400,
            path="/",
        )
    profile.csrf_token = csrf_token
    return profile
