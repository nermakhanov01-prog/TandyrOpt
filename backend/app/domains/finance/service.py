from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.timeutil import tenant_today
from app.domains.audit.service import record_audit_event
from app.domains.auth.models import Role
from app.domains.customers.models import Customer, CustomerCreditSettings
from app.domains.dispatch.models import Dispatch, DispatchItem, Driver
from app.domains.finance.allocation import explicit_map, live_entries, plan_allocations
from app.domains.finance.allocation import q2 as _q2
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
from app.domains.orders.models import Order, OrderPaymentStatus
from app.domains.tenants.models import TenantSettings

FINANCE_ROLES = {Role.OWNER.value, Role.ACCOUNTANT.value}

_DEBIT_ONLY = {
    LedgerOperationType.DELIVERY_CHARGE,
    LedgerOperationType.MANUAL_ADJUSTMENT_DEBIT,
    LedgerOperationType.PENALTY,
    LedgerOperationType.REFUND,
}
_CREDIT_ONLY = {
    LedgerOperationType.PAYMENT,
    LedgerOperationType.RETURN_CREDIT,
    LedgerOperationType.MANUAL_ADJUSTMENT_CREDIT,
    LedgerOperationType.DISCOUNT_CREDIT,
}


async def lock_customer(db: AsyncSession, *, tenant_id: uuid.UUID, customer_id: uuid.UUID) -> None:
    cust = (
        await db.execute(
            select(Customer.id)
            .where(Customer.tenant_id == tenant_id, Customer.id == customer_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if cust is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Customer not found")


async def _lock_customer_and_get_tail(
    db: AsyncSession, *, tenant_id: uuid.UUID, customer_id: uuid.UUID
) -> tuple[int, Decimal]:
    """Row-lock customer row to serialize concurrent ledger writes and prevent lost balance updates."""
    await lock_customer(db, tenant_id=tenant_id, customer_id=customer_id)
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


async def _customer_entries(
    db: AsyncSession, tenant_id: uuid.UUID, customer_id: uuid.UUID
) -> list[FinancialLedgerEntry]:
    return list(
        (
            await db.execute(
                select(FinancialLedgerEntry)
                .where(
                    FinancialLedgerEntry.tenant_id == tenant_id,
                    FinancialLedgerEntry.customer_id == customer_id,
                )
                .order_by(FinancialLedgerEntry.entry_seq.asc())
            )
        ).scalars().all()
    )


async def _explicit_for(
    db: AsyncSession, tenant_id: uuid.UUID, entries: list[FinancialLedgerEntry]
) -> dict[uuid.UUID, list[tuple[uuid.UUID, Decimal]]]:
    pids = [e.payment_id for e in entries if e.payment_id]
    if not pids:
        return {}
    rows = (
        await db.execute(
            select(Payment.id, Payment.explicit_allocations).where(
                Payment.tenant_id == tenant_id,
                Payment.id.in_(pids),
                Payment.explicit_allocations.is_not(None),
            )
        )
    ).all()
    return explicit_map(entries, {pid: rows_ for pid, rows_ in rows})


async def recompute_allocations(
    db: AsyncSession, *, tenant_id: uuid.UUID, customer_id: uuid.UUID
) -> None:
    """Rebuild active allocations for one customer. Caller must hold the customer lock."""
    await db.flush()
    entries = await _customer_entries(db, tenant_id, customer_id)
    planned, remaining = plan_allocations(entries, await _explicit_for(db, tenant_id, entries))
    by_id = {e.id: e for e in entries}

    charge_ids = [e.id for e in entries if e.amount_signed > 0]
    existing = []
    if charge_ids:
        existing = list(
            (
                await db.execute(
                    select(PaymentAllocation).where(
                        PaymentAllocation.tenant_id == tenant_id,
                        PaymentAllocation.charge_ledger_entry_id.in_(charge_ids),
                        PaymentAllocation.is_active.is_(True),
                    )
                )
            ).scalars().all()
        )
    wanted = {(p.credit_id, p.charge_id, p.amount, p.mode) for p in planned}
    kept: set = set()
    for row in existing:
        key = (row.credit_ledger_entry_id, row.charge_ledger_entry_id, _q2(row.allocated_amount), row.allocation_mode)
        if key in wanted and key not in kept:
            kept.add(key)
        else:
            row.is_active = False
    for p in planned:
        key = (p.credit_id, p.charge_id, p.amount, p.mode)
        if key in kept:
            continue
        kept.add(key)
        db.add(
            PaymentAllocation(
                tenant_id=tenant_id,
                payment_id=by_id[p.credit_id].payment_id,
                credit_ledger_entry_id=p.credit_id,
                charge_ledger_entry_id=p.charge_id,
                allocated_amount=p.amount,
                allocation_mode=p.mode,
                is_active=True,
            )
        )

    # Keep order payment status in sync with the delivery charge settlement.
    open_by_id = {c.id: amt for c, amt in remaining}
    live = live_entries(entries)
    charges = {
        e.order_id: e
        for e in live
        if e.operation_type == LedgerOperationType.DELIVERY_CHARGE.value and e.order_id
    }
    order_ids = {e.order_id for e in entries if e.order_id}
    if order_ids:
        orders = (
            await db.execute(select(Order).where(Order.tenant_id == tenant_id, Order.id.in_(order_ids)))
        ).scalars().all()
        for o in orders:
            ch = charges.get(o.id)
            if ch is None:
                status = OrderPaymentStatus.UNPAID
            else:
                left = open_by_id.get(ch.id, Decimal("0.00"))
                if left <= 0:
                    status = OrderPaymentStatus.PAID
                elif left < ch.amount_signed:
                    status = OrderPaymentStatus.PARTIALLY_PAID
                else:
                    status = OrderPaymentStatus.UNPAID
            if o.payment_status != status.value:
                o.payment_status = status.value
    await db.flush()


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
    if (operation_type in _DEBIT_ONLY and amt < 0) or (operation_type in _CREDIT_ONLY and amt > 0):
        raise AppError("VALIDATION_ERROR", status_code=422, detail="Invalid sign for ledger operation")

    last_seq, last_balance = await _lock_customer_and_get_tail(
        db, tenant_id=tenant_id, customer_id=customer_id
    )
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
            if (
                existing.customer_id != customer_id
                or existing.operation_type != operation_type.value
                or _q2(existing.amount_signed) != amt
            ):
                raise AppError("IDEMPOTENCY_CONFLICT", status_code=409)
            return existing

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
    await recompute_allocations(db, tenant_id=tenant_id, customer_id=customer_id)
    return entry


async def _term_days(db: AsyncSession, tenant_id: uuid.UUID, customer_id: uuid.UUID) -> int:
    credit = (
        await db.execute(
            select(CustomerCreditSettings.payment_term_days).where(
                CustomerCreditSettings.tenant_id == tenant_id,
                CustomerCreditSettings.customer_id == customer_id,
            )
        )
    ).scalar_one_or_none()
    if credit is not None:
        return int(credit)
    fallback = (
        await db.execute(
            select(Customer.payment_term_days).where(Customer.tenant_id == tenant_id, Customer.id == customer_id)
        )
    ).scalar_one_or_none()
    return int(fallback or 0)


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
    due_date = delivery_date + timedelta(days=await _term_days(db, tenant_id, customer_id))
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
        effective_date=await tenant_today(db, tenant_id),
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


async def _validate_explicit(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    amount: Decimal,
    lines: list[ExplicitAllocationInput],
) -> list[dict]:
    total = sum((_q2(x.allocated_amount) for x in lines), Decimal("0.00"))
    if total > amount:
        raise AppError(
            "ALLOCATION_EXCEEDS_PAYMENT", status_code=422, detail="Explicit allocations exceed payment amount"
        )
    entries = await _customer_entries(db, tenant_id, customer_id)
    charges = {e.id: e for e in live_entries(entries) if e.amount_signed > 0}
    planned, _ = plan_allocations(entries, await _explicit_for(db, tenant_id, entries))
    explicit_used: dict[uuid.UUID, Decimal] = {}
    for p in planned:
        if p.mode == AllocationMode.EXPLICIT.value:
            explicit_used[p.charge_id] = explicit_used.get(p.charge_id, Decimal("0.00")) + p.amount
    merged: dict[uuid.UUID, Decimal] = {}
    for line in lines:
        charge = charges.get(line.charge_ledger_entry_id)
        if charge is None:
            raise AppError("NOT_FOUND", status_code=404, detail="Charge ledger entry not found")
        merged[charge.id] = merged.get(charge.id, Decimal("0.00")) + _q2(line.allocated_amount)
        available = _q2(charge.amount_signed) - explicit_used.get(charge.id, Decimal("0.00"))
        if merged[charge.id] > available:
            raise AppError(
                "ALLOCATION_EXCEEDS_CHARGE", status_code=422, detail="Explicit allocation exceeds charge amount"
            )
    return [{"charge_ledger_entry_id": str(k), "allocated_amount": str(v)} for k, v in merged.items()]


async def _post_payment(db: AsyncSession, payment: Payment, actor_user_id: uuid.UUID) -> None:
    payment.status = PaymentStatus.CONFIRMED.value
    payment.confirmed_by_user_id = actor_user_id
    payment.confirmed_at = datetime.now(UTC)
    await post_ledger_entry(
        db,
        tenant_id=payment.tenant_id,
        customer_id=payment.customer_id,
        operation_type=LedgerOperationType.PAYMENT,
        amount_signed=-_q2(payment.amount),
        effective_date=payment.payment_date,
        order_id=payment.order_id,
        payment_id=payment.id,
        reason=f"Payment {payment.payment_number} ({payment.method})",
        created_by_user_id=actor_user_id,
    )


async def create_payment(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    payload: PaymentCreateRequest,
    idempotency_key: str | None = None,
    commit: bool = True,
    allow_cashier_policy: bool = True,
) -> Payment:
    if payload.method not in {m.value for m in PaymentMethod}:
        raise AppError("VALIDATION_ERROR", status_code=422, detail="Invalid payment method")
    amt = _q2(payload.amount)

    await lock_customer(db, tenant_id=tenant_id, customer_id=payload.customer_id)

    if idempotency_key:
        existing = (
            await db.execute(
                select(Payment).where(Payment.tenant_id == tenant_id, Payment.idempotency_key == idempotency_key)
            )
        ).scalar_one_or_none()
        if existing is not None:
            if (
                existing.customer_id != payload.customer_id
                or _q2(existing.amount) != amt
                or existing.method != payload.method
                or existing.order_id != payload.order_id
            ):
                raise AppError("IDEMPOTENCY_CONFLICT", status_code=409)
            return existing

    if payload.order_id is not None:
        owner = (
            await db.execute(
                select(Order.customer_id).where(Order.tenant_id == tenant_id, Order.id == payload.order_id)
            )
        ).scalar_one_or_none()
        if owner != payload.customer_id:
            raise AppError("NOT_FOUND", status_code=404, detail="Order not found for this customer")

    is_finance = actor_role in FINANCE_ROLES
    if payload.auto_confirm and not is_finance:
        raise AppError("FORBIDDEN", status_code=403, detail="Only owner or accountant can confirm payments")

    explicit = None
    if payload.allocation_mode == AllocationMode.EXPLICIT.value and payload.explicit_allocations:
        if not is_finance:
            raise AppError("FORBIDDEN", status_code=403, detail="Explicit allocation requires finance role")
        explicit = await _validate_explicit(
            db, tenant_id=tenant_id, customer_id=payload.customer_id, amount=amt,
            lines=payload.explicit_allocations,
        )

    confirm_now = payload.auto_confirm
    if not confirm_now and allow_cashier_policy and payload.method == PaymentMethod.CASH.value:
        confirm_now = bool(
            (
                await db.execute(
                    select(TenantSettings.auto_confirm_cashier_cash).where(TenantSettings.tenant_id == tenant_id)
                )
            ).scalar_one_or_none()
        )

    pay_date = payload.payment_date or await tenant_today(db, tenant_id)
    pay_num = f"PAY-{pay_date.strftime('%y%m%d')}-{uuid.uuid4().hex[:8].upper()}"
    payment = Payment(
        tenant_id=tenant_id,
        payment_number=pay_num,
        customer_id=payload.customer_id,
        order_id=payload.order_id,
        method=payload.method,
        status=PaymentStatus.PENDING.value,
        amount=amt,
        currency="KZT",
        payment_date=pay_date,
        reference_code=payload.reference_code,
        idempotency_key=idempotency_key,
        notes=payload.notes,
        explicit_allocations=explicit,
        created_by_user_id=actor_user_id,
    )
    db.add(payment)
    await db.flush()
    if confirm_now:
        await _post_payment(db, payment, actor_user_id)

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="PAYMENT_CREATED",
        entity_type="payment",
        entity_id=payment.id,
        after_state={"payment_number": pay_num, "method": payload.method, "status": payment.status, "amount": str(amt)},
    )
    if commit:
        await db.commit()
        await db.refresh(payment)
    return payment


async def _locked_pending_payment(db: AsyncSession, tenant_id: uuid.UUID, payment_id: uuid.UUID) -> Payment:
    customer_id = (
        await db.execute(select(Payment.customer_id).where(Payment.tenant_id == tenant_id, Payment.id == payment_id))
    ).scalar_one_or_none()
    if customer_id is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Payment not found")
    await lock_customer(db, tenant_id=tenant_id, customer_id=customer_id)
    payment = (
        await db.execute(
            select(Payment)
            .where(Payment.tenant_id == tenant_id, Payment.id == payment_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    if payment.status != PaymentStatus.PENDING.value:
        raise AppError("PAYMENT_ALREADY_PROCESSED", status_code=409, detail=f"Payment is already {payment.status}")
    return payment


async def confirm_payment(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    payment_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
) -> Payment:
    if actor_role not in FINANCE_ROLES:
        raise AppError("FORBIDDEN", status_code=403)
    payment = await _locked_pending_payment(db, tenant_id, payment_id)
    await _post_payment(db, payment, actor_user_id)
    await record_audit_event(
        db, tenant_id=tenant_id, actor_user_id=actor_user_id, actor_type="STAFF", actor_role=actor_role,
        action="PAYMENT_CONFIRMED", entity_type="payment", entity_id=payment.id,
    )
    await db.commit()
    await db.refresh(payment)
    return payment


async def reject_payment(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    payment_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: str,
    reason: str,
) -> Payment:
    if actor_role not in FINANCE_ROLES:
        raise AppError("FORBIDDEN", status_code=403)
    payment = await _locked_pending_payment(db, tenant_id, payment_id)
    payment.status = PaymentStatus.REJECTED.value
    payment.rejection_reason = reason.strip()
    cc = (
        await db.execute(
            select(CashCollection).where(CashCollection.tenant_id == tenant_id, CashCollection.payment_id == payment.id)
        )
    ).scalar_one_or_none()
    if cc is not None and cc.status == CashCollectionStatus.WITH_DRIVER.value:
        cc.status = CashCollectionStatus.CANCELLED.value
    await record_audit_event(
        db, tenant_id=tenant_id, actor_user_id=actor_user_id, actor_type="STAFF", actor_role=actor_role,
        action="PAYMENT_REJECTED", entity_type="payment", entity_id=payment.id, reason=payment.rejection_reason,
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
    idempotency_key: str | None = None,
) -> FinancialLedgerEntry:
    if actor_role not in FINANCE_ROLES:
        raise AppError("FORBIDDEN", status_code=403)
    allowed = {
        LedgerOperationType.OPENING_BALANCE.value,
        LedgerOperationType.MANUAL_ADJUSTMENT_DEBIT.value,
        LedgerOperationType.MANUAL_ADJUSTMENT_CREDIT.value,
        LedgerOperationType.PENALTY.value,
        LedgerOperationType.DISCOUNT_CREDIT.value,
        LedgerOperationType.REFUND.value,
        LedgerOperationType.ADJUSTMENT.value,
    }
    if payload.operation_type not in allowed:
        raise AppError("VALIDATION_ERROR", status_code=422, detail="Invalid adjustment operation_type")
    op = LedgerOperationType(payload.operation_type)
    amt = _q2(payload.amount)
    if op == LedgerOperationType.ADJUSTMENT and payload.direction is None:
        raise AppError("VALIDATION_ERROR", status_code=422, detail="direction is required for ADJUSTMENT")
    if op in _CREDIT_ONLY:
        signed = -amt
    elif op in _DEBIT_ONLY:
        signed = amt
    else:
        signed = -amt if payload.direction == "CREDIT" else amt

    await lock_customer(db, tenant_id=tenant_id, customer_id=payload.customer_id)
    if op == LedgerOperationType.REFUND:
        replay = None
        if idempotency_key:
            replay = (
                await db.execute(
                    select(FinancialLedgerEntry.id).where(
                        FinancialLedgerEntry.tenant_id == tenant_id,
                        FinancialLedgerEntry.idempotency_key == idempotency_key,
                    )
                )
            ).scalar_one_or_none()
        balance, _ = await get_customer_balance(db, tenant_id=tenant_id, customer_id=payload.customer_id)
        if replay is None and amt > -balance:
            raise AppError("REFUND_EXCEEDS_ADVANCE", status_code=422, detail="Refund exceeds customer advance")

    eff = payload.effective_date or await tenant_today(db, tenant_id)
    due = None
    if signed > 0:
        due = eff + timedelta(days=await _term_days(db, tenant_id, payload.customer_id))
    entry = await post_ledger_entry(
        db,
        tenant_id=tenant_id,
        customer_id=payload.customer_id,
        operation_type=op,
        amount_signed=signed,
        effective_date=eff,
        due_date=due,
        reason=payload.reason.strip(),
        created_by_user_id=actor_user_id,
        idempotency_key=idempotency_key,
    )
    await record_audit_event(
        db, tenant_id=tenant_id, actor_user_id=actor_user_id, actor_type="STAFF", actor_role=actor_role,
        action="LEDGER_MANUAL_ADJUSTMENT", entity_type="financial_ledger", entity_id=entry.id,
        reason=payload.reason.strip(), after_state={"operation_type": op.value, "amount_signed": str(signed)},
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
    if actor_role not in FINANCE_ROLES:
        raise AppError("FORBIDDEN", status_code=403)
    orig = (
        await db.execute(
            select(FinancialLedgerEntry).where(
                FinancialLedgerEntry.tenant_id == tenant_id, FinancialLedgerEntry.id == entry_id
            )
        )
    ).scalar_one_or_none()
    if orig is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Ledger entry not found")
    if orig.operation_type == LedgerOperationType.REVERSAL.value:
        raise AppError("CANNOT_REVERSE_REVERSAL", status_code=422, detail="Cannot reverse a reversal")

    await lock_customer(db, tenant_id=tenant_id, customer_id=orig.customer_id)
    existing_rev = (
        await db.execute(
            select(FinancialLedgerEntry.id).where(
                FinancialLedgerEntry.tenant_id == tenant_id, FinancialLedgerEntry.reversed_entry_id == orig.id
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
        effective_date=await tenant_today(db, tenant_id),
        order_id=orig.order_id,
        reversed_entry_id=orig.id,
        reason=f"Reversal of seq #{orig.entry_seq}: {reason.strip()}",
        created_by_user_id=actor_user_id,
    )
    if orig.payment_id is not None:
        pay = (
            await db.execute(select(Payment).where(Payment.tenant_id == tenant_id, Payment.id == orig.payment_id))
        ).scalar_one_or_none()
        if pay is not None:
            pay.status = PaymentStatus.REVERSED.value
        cc = (
            await db.execute(
                select(CashCollection).where(
                    CashCollection.tenant_id == tenant_id, CashCollection.payment_id == orig.payment_id
                )
            )
        ).scalar_one_or_none()
        if cc is not None and cc.status == CashCollectionStatus.WITH_DRIVER.value:
            cc.status = CashCollectionStatus.CANCELLED.value

    await record_audit_event(
        db, tenant_id=tenant_id, actor_user_id=actor_user_id, actor_type="STAFF", actor_role=actor_role,
        action="LEDGER_ENTRY_REVERSED", entity_type="financial_ledger", entity_id=rev.id,
        reason=reason.strip(), after_state={"reversed_entry_id": str(orig.id), "amount_signed": str(rev.amount_signed)},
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
    driver = (
        await db.execute(select(Driver.id).where(Driver.tenant_id == tenant_id, Driver.id == driver_id))
    ).scalar_one_or_none()
    if driver is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Driver not found")

    # Only customers served by this driver's routes can be collected from.
    stmt = (
        select(Dispatch.id, Order.id)
        .join(DispatchItem, (DispatchItem.tenant_id == Dispatch.tenant_id) & (DispatchItem.dispatch_id == Dispatch.id))
        .join(Order, (Order.tenant_id == DispatchItem.tenant_id) & (Order.id == DispatchItem.order_id))
        .where(
            Dispatch.tenant_id == tenant_id,
            Dispatch.driver_id == driver_id,
            Order.customer_id == payload.customer_id,
        )
        .order_by(Dispatch.delivery_date.desc())
        .limit(1)
    )
    if payload.dispatch_id is not None:
        stmt = stmt.where(Dispatch.id == payload.dispatch_id)
    if payload.order_id is not None:
        stmt = stmt.where(Order.id == payload.order_id)
    match = (await db.execute(stmt)).first()
    if match is None:
        raise AppError("FORBIDDEN", status_code=403, detail="Customer is not on this driver's route")

    await lock_customer(db, tenant_id=tenant_id, customer_id=payload.customer_id)
    if idempotency_key:
        prior = (
            await db.execute(
                select(Payment.id).where(Payment.tenant_id == tenant_id, Payment.idempotency_key == idempotency_key)
            )
        ).scalar_one_or_none()
        if prior is not None:
            prior_cc = (
                await db.execute(
                    select(CashCollection).where(CashCollection.tenant_id == tenant_id, CashCollection.payment_id == prior)
                )
            ).scalar_one_or_none()
            if prior_cc is None or prior_cc.driver_id != driver_id:
                raise AppError("IDEMPOTENCY_CONFLICT", status_code=409)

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
            auto_confirm=False,
        ),
        idempotency_key=idempotency_key,
        commit=False,
        allow_cashier_policy=False,
    )
    existing_cc = (
        await db.execute(
            select(CashCollection).where(CashCollection.tenant_id == tenant_id, CashCollection.payment_id == payment.id)
        )
    ).scalar_one_or_none()
    if existing_cc is not None:
        return existing_cc

    cc = CashCollection(
        tenant_id=tenant_id,
        driver_id=driver_id,
        dispatch_id=match[0],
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
    # STRICT INVARIANT: NEVER writes any row to financial_ledger!
    driver = (
        await db.execute(
            select(Driver.id).where(Driver.tenant_id == tenant_id, Driver.id == payload.driver_id).with_for_update()
        )
    ).scalar_one_or_none()
    if driver is None:
        raise AppError("NOT_FOUND", status_code=404, detail="Driver not found")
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
    if not open_collections:
        raise AppError("NO_CASH_TO_HAND_OVER", status_code=409, detail="Driver holds no cash")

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
        CashCollectionStatus.HANDED_OVER.value if discrepancy == 0 else CashCollectionStatus.DISCREPANCY.value
    )
    for c in open_collections:
        c.handover_id = ho.id
        c.status = target_status
    await record_audit_event(
        db, tenant_id=tenant_id, actor_user_id=actor_user_id, actor_type="STAFF", actor_role=actor_role,
        action="CASH_HANDOVER_RECORDED", entity_type="cash_handover", entity_id=ho.id,
        after_state={
            "driver_id": str(payload.driver_id), "expected": str(expected),
            "actual": str(actual), "discrepancy": str(discrepancy),
        },
    )
    await db.commit()
    await db.refresh(ho)
    return ho
