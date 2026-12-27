from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import RequestPrincipal, get_current_staff_principal
from app.core.security import create_csrf_token, verify_csrf_token
from app.domains.auth.schemas import AuthenticatedUserResponse, LoginRequest
from app.domains.auth.service import authenticate_staff_local, get_staff_profile

router = APIRouter(prefix="/v1/auth", tags=["auth"])


@router.post("/login", response_model=AuthenticatedUserResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthenticatedUserResponse:
    settings = get_settings()
    ip_address = request.client.host if request.client else None
    request_id = getattr(request.state, "request_id", None)
    access_token, csrf_token, profile = await authenticate_staff_local(
        db,
        email=payload.email,
        password=payload.password,
        tenant_slug=payload.tenant_slug,
        ip_address=ip_address,
        request_id=request_id,
    )

    response.set_cookie(
        key=settings.staff_cookie_name,
        value=access_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )
    response.set_cookie(
        key=settings.staff_csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )
    return profile


@router.post("/logout")
async def logout(
    response: Response,
    _principal: RequestPrincipal = Depends(get_current_staff_principal),
) -> dict[str, str]:
    settings = get_settings()
    response.delete_cookie(settings.staff_cookie_name, path="/")
    response.delete_cookie(settings.staff_csrf_cookie_name, path="/")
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
            max_age=settings.access_token_expire_minutes * 60,
            path="/",
        )
    profile.csrf_token = csrf_token
    return profile
