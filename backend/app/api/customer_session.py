from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import (
    CustomerPrincipal,
    get_current_customer_principal,
    require_customer_step_up,
)
from app.core.middleware import client_ip
from app.core.security import create_csrf_token, verify_csrf_token
from app.domains.customers import service as customer_service
from app.domains.customers.schemas import (
    CustomerLocationResponse,
    CustomerSessionExchangeRequest,
    CustomerSessionResponse,
    CustomerStepUpRequest,
)
from app.domains.tenants.models import Tenant

router = APIRouter(prefix="/v1/customer", tags=["customer-session"])


@router.post("/session", response_model=CustomerSessionResponse)
async def create_customer_session(
    payload: CustomerSessionExchangeRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> CustomerSessionResponse:
    settings = get_settings()
    session_jwt, csrf_token, profile = await customer_service.exchange_personal_link_token(
        db,
        raw_token=payload.token,
        ip_address=client_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    max_age = settings.customer_session_expire_hours * 3600
    response.set_cookie(
        key=settings.customer_cookie_name,
        value=session_jwt,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=settings.customer_csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=max_age,
        path="/",
    )
    return profile


@router.get("/me", response_model=CustomerSessionResponse)
async def customer_me(
    request: Request,
    response: Response,
    principal: CustomerPrincipal = Depends(get_current_customer_principal),
    db: AsyncSession = Depends(get_db),
) -> CustomerSessionResponse:
    settings = get_settings()
    customer = await customer_service.get_customer(
        db, tenant_id=principal.tenant_id, customer_id=principal.customer_id
    )
    tenant = (
        await db.execute(select(Tenant).where(Tenant.id == principal.tenant_id))
    ).scalar_one()

    existing_csrf = request.cookies.get(settings.customer_csrf_cookie_name, "")
    if existing_csrf and verify_csrf_token(existing_csrf, str(customer.id), settings):
        csrf_token = existing_csrf
    else:
        csrf_token = create_csrf_token(str(customer.id), settings)
        response.set_cookie(
            key=settings.customer_csrf_cookie_name,
            value=csrf_token,
            httponly=False,
            secure=settings.cookie_secure,
            samesite=settings.cookie_samesite,
            max_age=settings.customer_session_expire_hours * 3600,
            path="/",
        )

    active_locations = [
        CustomerLocationResponse.model_validate(loc)
        for loc in customer.locations
        if loc.is_active and loc.archived_at is None
    ]
    return CustomerSessionResponse(
        customer_id=customer.id,
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        shop_name=customer.shop_name,
        contact_person=customer.contact_person,
        allowed_payment_methods=list(customer.allowed_payment_methods),
        preferred_delivery_time=customer.preferred_delivery_time,
        locations=active_locations,
        step_up_verified=principal.step_up_verified,
        csrf_token=csrf_token,
    )


@router.post("/step-up")
async def customer_step_up(
    payload: CustomerStepUpRequest,
    response: Response,
    principal: CustomerPrincipal = Depends(get_current_customer_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    settings = get_settings()
    upgraded_jwt, step_up_until = await customer_service.verify_customer_step_up_pin(
        db,
        tenant_id=principal.tenant_id,
        customer_id=principal.customer_id,
        token_id=principal.token_id,
        pin=payload.pin,
    )
    response.set_cookie(
        key=settings.customer_cookie_name,
        value=upgraded_jwt,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.customer_session_expire_hours * 3600,
        path="/",
    )
    return {"status": "verified", "step_up_until": step_up_until.isoformat()}


@router.get("/financial-access-check")
async def customer_financial_access_check(
    principal: CustomerPrincipal = Depends(require_customer_step_up),
) -> dict[str, str]:
    """Step-up guarded check (Stage 8 attaches live ledger statement behind this guard)."""
    return {"status": "granted", "customer_id": str(principal.customer_id)}


@router.get("/statement")
async def customer_statement(
    principal: CustomerPrincipal = Depends(require_customer_step_up),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from app.domains.finance.ar_service import compute_ar_aging
    from app.domains.finance.models import FinancialLedgerEntry

    rows = await compute_ar_aging(db, tenant_id=principal.tenant_id, customer_id=principal.customer_id)
    entries = (
        await db.execute(
            select(FinancialLedgerEntry)
            .where(
                FinancialLedgerEntry.tenant_id == principal.tenant_id,
                FinancialLedgerEntry.customer_id == principal.customer_id,
            )
            .order_by(FinancialLedgerEntry.entry_seq.desc())
            .limit(100)
        )
    ).scalars().all()
    r = rows[0] if rows else None
    return {
        "balance": str(r.balance) if r else "0.00",
        "total_overdue": str(r.total_overdue) if r else "0.00",
        "next_due_date": r.next_due_date.isoformat() if r and r.next_due_date else None,
        "next_due_amount": str(r.next_due_amount) if r else "0.00",
        "entries": [
            {
                "id": str(e.id),
                "operation_type": e.operation_type,
                "amount": str(e.amount_signed),
                "balance_after": str(e.balance_after),
                "effective_date": e.effective_date.isoformat(),
                "due_date": e.due_date.isoformat() if e.due_date else None,
            }
            for e in entries
        ],
    }


@router.post("/logout")
async def customer_logout(
    response: Response,
    _principal: CustomerPrincipal = Depends(get_current_customer_principal),
) -> dict[str, str]:
    settings = get_settings()
    response.delete_cookie(settings.customer_cookie_name, path="/")
    response.delete_cookie(settings.customer_csrf_cookie_name, path="/")
    return {"status": "logged_out"}
