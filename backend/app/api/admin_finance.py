from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import RequestPrincipal, require_roles
from app.core.errors import AppError
from app.domains.auth.models import Role
from app.domains.dispatch.service import get_driver_for_user
from app.domains.finance.models import (
    CashCollection,
    CashHandover,
    FinancialLedgerEntry,
    Payment,
)
from app.domains.finance.schemas import (
    CashCollectionResponse,
    CashHandoverRequest,
    CashHandoverResponse,
    CustomerBalanceResponse,
    DriverCashCollectRequest,
    LedgerEntryResponse,
    ManualAdjustmentRequest,
    PaymentCreateRequest,
    PaymentResponse,
    ReverseEntryRequest,
)
from app.domains.finance.service import (
    confirm_payment,
    create_manual_adjustment,
    create_payment,
    get_customer_balance,
    record_cash_handover,
    record_driver_cash_collection,
    reverse_ledger_entry,
)

router = APIRouter(prefix="/v1/admin", tags=["admin-finance"])


@router.get("/ledger", response_model=list[LedgerEntryResponse])
async def list_ledger_ep(
    customer_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[LedgerEntryResponse]:
    stmt = select(FinancialLedgerEntry).where(
        FinancialLedgerEntry.tenant_id == principal.tenant_id
    )
    if customer_id is not None:
        stmt = stmt.where(FinancialLedgerEntry.customer_id == customer_id)
    stmt = stmt.order_by(FinancialLedgerEntry.created_at.desc(), FinancialLedgerEntry.entry_seq.desc()).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [LedgerEntryResponse.model_validate(r) for r in rows]


@router.get("/customers/{customer_id}/balance", response_model=CustomerBalanceResponse)
async def get_customer_balance_ep(
    customer_id: uuid.UUID,
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> CustomerBalanceResponse:
    bal, cnt = await get_customer_balance(
        db, tenant_id=principal.tenant_id, customer_id=customer_id
    )
    return CustomerBalanceResponse(customer_id=customer_id, balance=bal, entry_count=cnt)


@router.post(
    "/ledger/manual-adjustment",
    response_model=LedgerEntryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def manual_adjustment_ep(
    payload: ManualAdjustmentRequest,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> LedgerEntryResponse:
    entry = await create_manual_adjustment(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        payload=payload,
    )
    return LedgerEntryResponse.model_validate(entry)


@router.post("/ledger/{entry_id}/reverse", response_model=LedgerEntryResponse)
async def reverse_entry_ep(
    entry_id: uuid.UUID,
    payload: ReverseEntryRequest,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> LedgerEntryResponse:
    rev = await reverse_ledger_entry(
        db,
        tenant_id=principal.tenant_id,
        entry_id=entry_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        reason=payload.reason,
    )
    return LedgerEntryResponse.model_validate(rev)


@router.get("/payments", response_model=list[PaymentResponse])
async def list_payments_ep(
    customer_id: uuid.UUID | None = Query(default=None),
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[PaymentResponse]:
    stmt = select(Payment).where(Payment.tenant_id == principal.tenant_id)
    if customer_id is not None:
        stmt = stmt.where(Payment.customer_id == customer_id)
    rows = (await db.execute(stmt.order_by(Payment.created_at.desc()))).scalars().all()
    return [PaymentResponse.model_validate(r) for r in rows]


@router.post("/payments", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
async def create_payment_ep(
    payload: PaymentCreateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> PaymentResponse:
    pay = await create_payment(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        payload=payload,
        idempotency_key=idempotency_key,
    )
    return PaymentResponse.model_validate(pay)


@router.post("/payments/{payment_id}/confirm", response_model=PaymentResponse)
async def confirm_payment_ep(
    payment_id: uuid.UUID,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> PaymentResponse:
    pay = await confirm_payment(
        db,
        tenant_id=principal.tenant_id,
        payment_id=payment_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
    )
    return PaymentResponse.model_validate(pay)


@router.get("/cash-collections", response_model=list[CashCollectionResponse])
async def list_cash_collections_ep(
    driver_id: uuid.UUID | None = Query(default=None),
    principal: RequestPrincipal = Depends(
        require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT, Role.OPERATOR)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[CashCollectionResponse]:
    stmt = select(CashCollection).where(CashCollection.tenant_id == principal.tenant_id)
    if driver_id is not None:
        stmt = stmt.where(CashCollection.driver_id == driver_id)
    rows = (await db.execute(stmt.order_by(CashCollection.collected_at.desc()))).scalars().all()
    return [CashCollectionResponse.model_validate(r) for r in rows]


@router.post(
    "/cash-collections",
    response_model=CashCollectionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def driver_collect_cash_ep(
    payload: DriverCashCollectRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: RequestPrincipal = Depends(
        require_roles(Role.DRIVER, Role.OWNER, Role.ADMIN, Role.ACCOUNTANT)
    ),
    db: AsyncSession = Depends(get_db),
) -> CashCollectionResponse:
    if principal.role == Role.DRIVER:
        drv = await get_driver_for_user(
            db, tenant_id=principal.tenant_id, user_id=principal.actor_id
        )
        driver_id = drv.id
    elif payload.driver_id is not None:
        driver_id = payload.driver_id
    else:
        raise AppError("VALIDATION_ERROR", status_code=422, detail="driver_id is required")

    cc = await record_driver_cash_collection(
        db,
        tenant_id=principal.tenant_id,
        driver_id=driver_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        payload=payload,
        idempotency_key=idempotency_key,
    )
    return CashCollectionResponse.model_validate(cc)


@router.get("/cash-handovers", response_model=list[CashHandoverResponse])
async def list_cash_handovers_ep(
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> list[CashHandoverResponse]:
    rows = (
        await db.execute(
            select(CashHandover)
            .where(CashHandover.tenant_id == principal.tenant_id)
            .order_by(CashHandover.handed_over_at.desc())
        )
    ).scalars().all()
    return [CashHandoverResponse.model_validate(r) for r in rows]


@router.post(
    "/cash-handovers",
    response_model=CashHandoverResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_cash_handover_ep(
    payload: CashHandoverRequest,
    principal: RequestPrincipal = Depends(require_roles(Role.OWNER, Role.ADMIN, Role.ACCOUNTANT)),
    db: AsyncSession = Depends(get_db),
) -> CashHandoverResponse:
    ho = await record_cash_handover(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.actor_id,
        actor_role=principal.role.value,
        payload=payload,
    )
    return CashHandoverResponse.model_validate(ho)
