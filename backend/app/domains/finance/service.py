from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domains.audit.service import record_audit_event
from app.domains.customers.models import Customer, CustomerCreditSettings
from app.domains.finance.models import (
    AllocationMode,
    CashCollection,
    CashCollectionStatus,
    CashHandover,
    FinancialLedgerEntry,
    LedgerOperationType,
    Payment,
    PaymentAllocation,
    PaymentMethod,
    PaymentStatus,
)
from app.domains.finance.schemas import (
    CashHandoverRequest,
    DriverCashCollectRequest,
    ExplicitAllocationInput,
    ManualAdjustmentRequest,
    PaymentCreateRequest,
)


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


async def _lock_customer_and_get_tail(
    db: AsyncSession, *, tenant_id: uuid.UUID, customer_id: uuid.UUID
) -> tuple[int, Decimal]:
    """Row-lock customer row to serialize concurrent ledger writes and prevent lost balance updates."""
    cust = (
        await db.execute(
            select(Customer.id)
            .where(Customer.tenant_id == tenant_id, Customer.id == customer_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if cust is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Customer not found")

    last = (
        await db.execute(
            select(FinancialLedgerEntry.entry_seq, FinancialLedgerEntry.balance_after)
            .where(
                FinancialLedgerEntry.tenant_id == tenant_id,
                FinancialLedgerEntry.customer_id == customer_id,
            )
            .order_by(FinancialLedgerEntry.entry_seq.desc())
            .limit(1)
        )
    ).first()
    if last is None:
        return 0, Decimal("0.00")
    return int(last[0]), _q2(Decimal(str(last[1])))


async def post_ledger_entry(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    operation_type: LedgerOperationType,
    amount_signed: Decimal,
    effective_date: date,
    reason: str,
    created_by_user_id: uuid.UUID | None = None,
    due_date: date | None = None,
    order_id: uuid.UUID | None = None,
    delivery_id: uuid.UUID | None = None,
    return_id: uuid.UUID | None = None,
    payment_id: uuid.UUID | None = None,
    reversed_entry_id: uuid.UUID | None = None,
    idempotency_key: str | None = None,
) -> FinancialLedgerEntry:
    amt = _q2(amount_signed)
    if amt == Decimal("0.00"):
        raise AppError("VALIDATION_ERROR", status_code=422, detail="Ledger amount cannot be zero")

    if idempotency_key:
        existing = (
            await db.execute(
                select(FinancialLedgerEntry).where(
                    FinancialLedgerEntry.tenant_id == tenant_id,
                    FinancialLedgerEntry.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

    last_seq, last_balance = await _lock_customer_and_get_tail(
        db, tenant_id=tenant_id, customer_id=customer_id
    )
    entry = FinancialLedgerEntry(
        tenant_id=tenant_id,
        customer_id=customer_id,
        entry_seq=last_seq + 1,
        operation_type=operation_type.value,
        amount_signed=amt,
        balance_after=_q2(last_balance + amt),
        currency="KZT",
        effective_date=effective_date,
        due_date=due_date,
        order_id=order_id,
        delivery_id=delivery_id,
        return_id=return_id,
        payment_id=payment_id,
        reversed_entry_id=reversed_entry_id,
        reason=reason,
        idempotency_key=idempotency_key,
        created_by_user_id=created_by_user_id,
    )
    db.add(entry)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise AppError(
            "DUPLICATE_LEDGER_ENTRY",
            status_code=409,
            detail="Duplicate ledger operation for this business entity",
        ) from exc
    return entry


async def post_delivery_charge(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    order_id: uuid.UUID,
    delivery_id: uuid.UUID,
    delivered_total: Decimal,
    delivery_date: date,
    actor_user_id: uuid.UUID | None,
) -> FinancialLedgerEntry | None:
    amt = _q2(delivered_total)
    if amt <= Decimal("0.00"):
        return None
    credit = (
        await db.execute(
            select(CustomerCreditSettings).where(
                CustomerCreditSettings.tenant_id == tenant_id,
                CustomerCreditSettings.customer_id == customer_id,
            )
        )
    ).scalar_one_or_none()
    term_days = credit.payment_term_days if credit else 0
    due_date = delivery_date + timedelta(days=term_days)
    return await post_ledger_entry(
        db,
        tenant_id=tenant_id,
        customer_id=customer_id,
        operation_type=LedgerOperationType.DELIVERY_CHARGE,
        amount_signed=amt,
        effective_date=delivery_date,
        due_date=due_date,
        order_id=order_id,
        delivery_id=delivery_id,
        reason="Delivery charge posted on confirmed delivery",
        created_by_user_id=actor_user_id,
    )


async def post_return_credit(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    order_id: uuid.UUID,
    delivery_id: uuid.UUID,
    return_id: uuid.UUID,
    credit_amount: Decimal,
    actor_user_id: uuid.UUID | None,
) -> FinancialLedgerEntry | None:
    amt = _q2(credit_amount)
    if amt <= Decimal("0.00"):
        return None
    return await post_ledger_entry(
        db,
        tenant_id=tenant_id,
        customer_id=customer_id,
        operation_type=LedgerOperationType.RETURN_CREDIT,
        amount_signed=-amt,
        effective_date=datetime.now(UTC).date(),
        order_id=order_id,
        delivery_id=delivery_id,
        return_id=return_id,
        reason="Return credit posted on approved return",
        created_by_user_id=actor_user_id,
    )


async def get_customer_balance(
    db: AsyncSession, *, tenant_id: uuid.UUID, customer_id: uuid.UUID
) -> tuple[Decimal, int]:
    row = (
        await db.execute(
            select(
                func.coalesce(func.sum(FinancialLedgerEntry.amount_signed), 0),
                func.count(FinancialLedgerEntry.id),
            ).where(
                FinancialLedgerEntry.tenant_id == tenant_id,
                FinancialLedgerEntry.customer_id == customer_id,
            )
        )
    ).one()
    return _q2(Decimal(str(row[0]))), int(row[1])


async def _allocate_payment_fifo_or_explicit(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    payment: Payment,
    allocation_mode: str,
    explicit_allocations: list[ExplicitAllocationInput],
) -> None:
    remaining = _q2(payment.amount)
    if allocation_mode == AllocationMode.EXPLICIT.value and explicit_allocations:
        for line in explicit_allocations:
            alloc_amt = _q2(line.allocated_amount)
            if alloc_amt > remaining:
                raise AppError(
                    "ALLOCATION_EXCEEDS_PAYMENT",
                    status_code=422,
                    detail="Explicit allocations exceed payment amount",
                )
            charge = (
                await db.execute(
                    select(FinancialLedgerEntry).where(
                        FinancialLedgerEntry.tenant_id == tenant_id,
                        FinancialLedgerEntry.customer_id == customer_id,
                        FinancialLedgerEntry.id == line.charge_ledger_entry_id,
                        FinancialLedgerEntry.amount_signed > 0,
                    )
                )
            ).scalar_one_or_none()
            if charge is None:
                raise AppError("NOT_FOUND", status_code=404, detail="Charge ledger entry not found")
            db.add(
                PaymentAllocation(
                    tenant_id=tenant_id,
                    payment_id=payment.id,
                    charge_ledger_entry_id=charge.id,
                    allocated_amount=alloc_amt,
                    allocation_mode=AllocationMode.EXPLICIT.value,
                    is_active=True,
                )
            )
            remaining = _q2(remaining - alloc_amt)
        return

    # FIFO allocation across open positive charges (oldest effective_date / entry_seq first)
    reversed_ids_subq = (
        select(FinancialLedgerEntry.reversed_entry_id)
        .where(
            FinancialLedgerEntry.tenant_id == tenant_id,
            FinancialLedgerEntry.reversed_entry_id.is_not(None),
        )
        .scalar_subquery()
    )
    charges = (
        await db.execute(
            select(FinancialLedgerEntry)
            .where(
                FinancialLedgerEntry.tenant_id == tenant_id,
                FinancialLedgerEntry.customer_id == customer_id,
                FinancialLedgerEntry.amount_signed > 0,
                FinancialLedgerEntry.operation_type != LedgerOperationType.REVERSAL.value,
                FinancialLedgerEntry.id.not_in(reversed_ids_subq),
            )
            .order_by(FinancialLedgerEntry.effective_date.asc(), FinancialLedgerEntry.entry_seq.asc())
        )
    ).scalars().all()

    if not charges:
        return

    charge_ids = [c.id for c in charges]
    alloc_rows = (
        await db.execute(
            select(
                PaymentAllocation.charge_ledger_entry_id,
                func.coalesce(func.sum(PaymentAllocation.allocated_amount), 0),
            )
            .where(
                PaymentAllocation.tenant_id == tenant_id,
                PaymentAllocation.charge_ledger_entry_id.in_(charge_ids),
                PaymentAllocation.is_active.is_(True),
            )
            .group_by(PaymentAllocation.charge_ledger_entry_id)
        )
    ).all()
    already_paid = {cid: _q2(Decimal(str(amt))) for cid, amt in alloc_rows}

    for charge in charges:
        if remaining <= Decimal("0.00"):
            break
        open_amt = _q2(charge.amount_signed - already_paid.get(charge.id, Decimal("0.00")))
        if open_amt <= Decimal("0.00"):
            continue
        take = min(remaining, open_amt)
        db.add(
            PaymentAllocation(
                tenant_id=tenant_id,
                payment_id=payment.id,
                charge_ledger_entry_id=charge.id,
                allocated_amount=take,
                allocation_mode=AllocationMode.FIFO.value,
                is_active=True,
            )
        )
        remaining = _q2(remaining - take)


async def create_payment(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    payload: PaymentCreateRequest,
    idempotency_key: str | None = None,
    commit: bool = True,
) -> Payment:
    if payload.method not in {m.value for m in PaymentMethod}:
        raise AppError("VALIDATION_ERROR", status_code=422, detail="Invalid payment method")

    if idempotency_key:
        existing = (
            await db.execute(
                select(Payment).where(
                    Payment.tenant_id == tenant_id,
                    Payment.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

    pay_date = payload.payment_date or datetime.now(UTC).date()
    pay_num = f"PAY-{pay_date.strftime('%y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    amt = _q2(payload.amount)

    payment = Payment(
        tenant_id=tenant_id,
        payment_number=pay_num,
        customer_id=payload.customer_id,
        order_id=payload.order_id,
        method=payload.method,
        status=PaymentStatus.CONFIRMED.value if payload.auto_confirm else PaymentStatus.PENDING.value,
        amount=amt,
        currency="KZT",
        payment_date=pay_date,
        reference_code=payload.reference_code,
        idempotency_key=idempotency_key,
        notes=payload.notes,
        created_by_user_id=actor_user_id,
        confirmed_by_user_id=actor_user_id if payload.auto_confirm else None,
        confirmed_at=datetime.now(UTC) if payload.auto_confirm else None,
    )
    db.add(payment)
    await db.flush()

    if payload.auto_confirm:
        await post_ledger_entry(
            db,
            tenant_id=tenant_id,
            customer_id=payload.customer_id,
            operation_type=LedgerOperationType.PAYMENT,
            amount_signed=-amt,
            effective_date=pay_date,
            order_id=payload.order_id,
            payment_id=payment.id,
            reason=f"Payment {pay_num} ({payload.method})",
            created_by_user_id=actor_user_id,
        )
        await _allocate_payment_fifo_or_explicit(
            db,
            tenant_id=tenant_id,
            customer_id=payload.customer_id,
            payment=payment,
            allocation_mode=payload.allocation_mode,
            explicit_allocations=payload.explicit_allocations,
        )

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="PAYMENT_CREATED",
        entity_type="payment",
        entity_id=payment.id,
        after_state={
            "payment_number": pay_num,
            "method": payload.method,
            "status": payment.status,
            "amount": str(amt),
        },
    )
    if commit:
        await db.commit()
        await db.refresh(payment)
    return payment


async def confirm_payment(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    payment_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
) -> Payment:
    payment = (
        await db.execute(
            select(Payment)
            .where(Payment.tenant_id == tenant_id, Payment.id == payment_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if payment is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Payment not found")
    if payment.status != PaymentStatus.PENDING.value:
        raise AppError(
            "PAYMENT_ALREADY_PROCESSED",
            status_code=409,
            detail=f"Payment is already {payment.status}",
        )

    payment.status = PaymentStatus.CONFIRMED.value
    payment.confirmed_by_user_id = actor_user_id
    payment.confirmed_at = datetime.now(UTC)

    await post_ledger_entry(
        db,
        tenant_id=tenant_id,
        customer_id=payment.customer_id,
        operation_type=LedgerOperationType.PAYMENT,
        amount_signed=-payment.amount,
        effective_date=payment.payment_date,
        order_id=payment.order_id,
        payment_id=payment.id,
        reason=f"Payment {payment.payment_number} confirmed",
        created_by_user_id=actor_user_id,
    )
    await _allocate_payment_fifo_or_explicit(
        db,
        tenant_id=tenant_id,
        customer_id=payment.customer_id,
        payment=payment,
        allocation_mode=AllocationMode.FIFO.value,
        explicit_allocations=[],
    )
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="PAYMENT_CONFIRMED",
        entity_type="payment",
        entity_id=payment.id,
    )
    await db.commit()
    await db.refresh(payment)
    return payment


async def create_manual_adjustment(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    payload: ManualAdjustmentRequest,
) -> FinancialLedgerEntry:
    allowed = {
        LedgerOperationType.OPENING_BALANCE.value,
        LedgerOperationType.MANUAL_ADJUSTMENT_DEBIT.value,
        LedgerOperationType.MANUAL_ADJUSTMENT_CREDIT.value,
        LedgerOperationType.PENALTY.value,
    }
    if payload.operation_type not in allowed:
        raise AppError("VALIDATION_ERROR", status_code=422, detail="Invalid adjustment operation_type")

    op = LedgerOperationType(payload.operation_type)
    signed = (
        -_q2(payload.amount)
        if op == LedgerOperationType.MANUAL_ADJUSTMENT_CREDIT
        else _q2(payload.amount)
    )
    eff = payload.effective_date or datetime.now(UTC).date()
    entry = await post_ledger_entry(
        db,
        tenant_id=tenant_id,
        customer_id=payload.customer_id,
        operation_type=op,
        amount_signed=signed,
        effective_date=eff,
        due_date=eff if signed > 0 else None,
        reason=payload.reason.strip(),
        created_by_user_id=actor_user_id,
    )
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="LEDGER_MANUAL_ADJUSTMENT",
        entity_type="financial_ledger",
        entity_id=entry.id,
        reason=payload.reason.strip(),
        after_state={"operation_type": op.value, "amount_signed": str(signed)},
    )
    await db.commit()
    await db.refresh(entry)
    return entry


async def reverse_ledger_entry(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    entry_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    reason: str,
) -> FinancialLedgerEntry:
    orig = (
        await db.execute(
            select(FinancialLedgerEntry).where(
                FinancialLedgerEntry.tenant_id == tenant_id,
                FinancialLedgerEntry.id == entry_id,
            )
        )
    ).scalar_one_or_none()
    if orig is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Ledger entry not found")
    if orig.operation_type == LedgerOperationType.REVERSAL.value:
        raise AppError("CANNOT_REVERSE_REVERSAL", status_code=422, detail="Cannot reverse a reversal")

    existing_rev = (
        await db.execute(
            select(FinancialLedgerEntry).where(
                FinancialLedgerEntry.tenant_id == tenant_id,
                FinancialLedgerEntry.reversed_entry_id == orig.id,
            )
        )
    ).scalar_one_or_none()
    if existing_rev is not None:
        raise AppError("ALREADY_REVERSED", status_code=409, detail="Ledger entry already reversed")

    rev = await post_ledger_entry(
        db,
        tenant_id=tenant_id,
        customer_id=orig.customer_id,
        operation_type=LedgerOperationType.REVERSAL,
        amount_signed=-orig.amount_signed,
        effective_date=datetime.now(UTC).date(),
        order_id=orig.order_id,
        reversed_entry_id=orig.id,
        reason=f"Reversal of seq #{orig.entry_seq}: {reason.strip()}",
        created_by_user_id=actor_user_id,
    )

    # If reversing a payment, mark payment REVERSED and deactivate its allocations
    if orig.payment_id is not None:
        pay = (
            await db.execute(
                select(Payment).where(
                    Payment.tenant_id == tenant_id, Payment.id == orig.payment_id
                )
            )
        ).scalar_one_or_none()
        if pay is not None:
            pay.status = PaymentStatus.REVERSED.value
        allocs = (
            await db.execute(
                select(PaymentAllocation).where(
                    PaymentAllocation.tenant_id == tenant_id,
                    PaymentAllocation.payment_id == orig.payment_id,
                    PaymentAllocation.is_active.is_(True),
                )
            )
        ).scalars().all()
        for al in allocs:
            al.is_active = False

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="LEDGER_ENTRY_REVERSED",
        entity_type="financial_ledger",
        entity_id=rev.id,
        reason=reason.strip(),
        after_state={"reversed_entry_id": str(orig.id), "amount_signed": str(rev.amount_signed)},
    )
    await db.commit()
    await db.refresh(rev)
    return rev


async def record_driver_cash_collection(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    driver_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    payload: DriverCashCollectRequest,
    idempotency_key: str | None = None,
) -> CashCollection:
    # Stage 1 of 3-Stage Cash Custody: customer debt reduces immediately via CONFIRMED CASH payment;
    # physical cash sits WITH_DRIVER until CashHandover!
    payment = await create_payment(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        payload=PaymentCreateRequest(
            customer_id=payload.customer_id,
            order_id=payload.order_id,
            method=PaymentMethod.CASH.value,
            amount=payload.amount,
            notes=payload.notes or "Cash collected by driver",
            auto_confirm=True,
        ),
        idempotency_key=idempotency_key,
        commit=False,
    )
    # Check if CashCollection already exists for idempotent replay
    existing_cc = (
        await db.execute(
            select(CashCollection).where(
                CashCollection.tenant_id == tenant_id,
                CashCollection.payment_id == payment.id,
            )
        )
    ).scalar_one_or_none()
    if existing_cc is not None:
        return existing_cc

    cc = CashCollection(
        tenant_id=tenant_id,
        driver_id=driver_id,
        dispatch_id=payload.dispatch_id,
        customer_id=payload.customer_id,
        order_id=payload.order_id,
        payment_id=payment.id,
        amount=_q2(payload.amount),
        status=CashCollectionStatus.WITH_DRIVER.value,
    )
    db.add(cc)
    await db.commit()
    await db.refresh(cc)
    return cc


async def record_cash_handover(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    payload: CashHandoverRequest,
) -> CashHandover:
    # Stage 2/3 of 3-Stage Cash Custody: moves cash from driver to bakery cashbox.
    # STRICT INVARIANT: NEVER writes any row to financial_ledger!
    open_collections = (
        await db.execute(
            select(CashCollection)
            .where(
                CashCollection.tenant_id == tenant_id,
                CashCollection.driver_id == payload.driver_id,
                CashCollection.status == CashCollectionStatus.WITH_DRIVER.value,
            )
            .with_for_update()
        )
    ).scalars().all()

    expected = _q2(sum((c.amount for c in open_collections), Decimal("0.00")))
    actual = _q2(payload.actual_amount)
    discrepancy = _q2(actual - expected)

    ho = CashHandover(
        tenant_id=tenant_id,
        driver_id=payload.driver_id,
        expected_amount=expected,
        actual_amount=actual,
        discrepancy_amount=discrepancy,
        notes=payload.notes,
        received_by_user_id=actor_user_id,
    )
    db.add(ho)
    await db.flush()

    target_status = (
        CashCollectionStatus.HANDED_OVER.value
        if discrepancy == Decimal("0.00")
        else CashCollectionStatus.DISCREPANCY.value
    )
    for c in open_collections:
        c.handover_id = ho.id
        c.status = target_status

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="CASH_HANDOVER_RECORDED",
        entity_type="cash_handover",
        entity_id=ho.id,
        after_state={
            "driver_id": str(payload.driver_id),
            "expected": str(expected),
            "actual": str(actual),
            "discrepancy": str(discrepancy),
        },
    )
    await db.commit()
    await db.refresh(ho)
    return ho
