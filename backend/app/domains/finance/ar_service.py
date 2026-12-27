from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.customers.models import CreditPolicy, Customer, CustomerCreditSettings
from app.domains.finance.models import (
    FinancialLedgerEntry,
    LedgerOperationType,
    PaymentAllocation,
)
from app.domains.notifications.models import (
    Notification,
    NotificationChannel,
    NotificationStatus,
)


class AgingBucket(StrEnum):
    NOT_DUE = "NOT_DUE"
    OVERDUE_1_7 = "OVERDUE_1_7"
    OVERDUE_8_14 = "OVERDUE_8_14"
    OVERDUE_15_30 = "OVERDUE_15_30"
    OVERDUE_31_PLUS = "OVERDUE_31_PLUS"


def _q2(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def classify_aging_bucket(due_date: date | None, as_of_date: date) -> tuple[AgingBucket, int]:
    """Classify an open charge into its exact aging bucket by days overdue."""
    if due_date is None:
        return AgingBucket.NOT_DUE, 0
    days = (as_of_date - due_date).days
    if days <= 0:
        return AgingBucket.NOT_DUE, 0
    if days <= 7:
        return AgingBucket.OVERDUE_1_7, days
    if days <= 14:
        return AgingBucket.OVERDUE_8_14, days
    if days <= 30:
        return AgingBucket.OVERDUE_15_30, days
    return AgingBucket.OVERDUE_31_PLUS, days


def build_whatsapp_reminder_url(
    *, phone: str, shop_name: str, debt_amount: Decimal, overdue_days: int, locale: str = "ru"
) -> tuple[str, str]:
    digits = "".join(ch for ch in phone if ch.isdigit())
    if locale == "kk":
        text = (
            f"Сәлеметсіз бе! «{shop_name}» дүкені бойынша {debt_amount} ₸ берешек "
            f"(мерзімі өткені: {overdue_days} күн) бар екенін еске саламыз. Рақмет!"
        )
    else:
        text = (
            f"Здравствуйте! Напоминаем о задолженности магазина «{shop_name}» на сумму "
            f"{debt_amount} ₸ (просрочка {overdue_days} дн.). Просим произвести оплату. Спасибо!"
        )
    url = f"https://wa.me/{digits}?text={quote(text)}" if digits else ""
    return text, url


@dataclass(frozen=True)
class CustomerAgingRow:
    customer_id: uuid.UUID
    shop_name: str
    contact_person: str
    phone: str
    whatsapp: str | None
    balance: Decimal
    advance_balance: Decimal
    not_due: Decimal
    overdue_1_7: Decimal
    overdue_8_14: Decimal
    overdue_15_30: Decimal
    overdue_31_plus: Decimal
    total_overdue: Decimal
    max_days_overdue: int
    whatsapp_reminder_url: str


@dataclass(frozen=True)
class CreditCheckResult:
    allowed: bool
    requires_approval: bool
    policy: str
    current_balance: Decimal
    projected_balance: Decimal
    credit_limit: Decimal | None
    max_days_overdue: int
    violations: list[str]


async def compute_ar_aging(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    as_of_date: date | None = None,
    customer_id: uuid.UUID | None = None,
) -> list[CustomerAgingRow]:
    ref_date = as_of_date or datetime.now(UTC).date()
    cust_stmt = select(Customer).where(Customer.tenant_id == tenant_id)
    if customer_id is not None:
        cust_stmt = cust_stmt.where(Customer.id == customer_id)
    customers = list((await db.execute(cust_stmt.order_by(Customer.shop_name.asc()))).scalars().all())
    if not customers:
        return []

    cids = [c.id for c in customers]
    entries = list(
        (
            await db.execute(
                select(FinancialLedgerEntry)
                .where(
                    FinancialLedgerEntry.tenant_id == tenant_id,
                    FinancialLedgerEntry.customer_id.in_(cids),
                )
                .order_by(
                    FinancialLedgerEntry.customer_id.asc(),
                    FinancialLedgerEntry.effective_date.asc(),
                    FinancialLedgerEntry.entry_seq.asc(),
                )
            )
        ).scalars().all()
    )

    reversed_ids = {e.reversed_entry_id for e in entries if e.reversed_entry_id is not None}

    alloc_rows = (
        await db.execute(
            select(
                PaymentAllocation.charge_ledger_entry_id,
                func.coalesce(func.sum(PaymentAllocation.allocated_amount), 0),
            )
            .where(
                PaymentAllocation.tenant_id == tenant_id,
                PaymentAllocation.is_active.is_(True),
            )
            .group_by(PaymentAllocation.charge_ledger_entry_id)
        )
    ).all()
    alloc_map = {eid: _q2(Decimal(str(amt))) for eid, amt in alloc_rows}

    entries_by_cust: dict[uuid.UUID, list[FinancialLedgerEntry]] = {c.id: [] for c in customers}
    for e in entries:
        entries_by_cust[e.customer_id].append(e)

    results: list[CustomerAgingRow] = []
    for c in customers:
        c_entries = entries_by_cust[c.id]
        balance = _q2(sum((e.amount_signed for e in c_entries), Decimal("0.00")))
        advance = _q2(abs(balance)) if balance < Decimal("0.00") else Decimal("0.00")

        # Collect open positive charges (not reversed)
        open_charges: list[tuple[FinancialLedgerEntry, Decimal]] = []
        unallocated_credits = Decimal("0.00")

        for e in c_entries:
            if e.id in reversed_ids or e.operation_type == LedgerOperationType.REVERSAL.value:
                continue
            if e.amount_signed > 0:
                paid_via_alloc = alloc_map.get(e.id, Decimal("0.00"))
                rem = _q2(max(Decimal("0.00"), e.amount_signed - paid_via_alloc))
                if rem > Decimal("0.00"):
                    open_charges.append((e, rem))
            elif e.operation_type != LedgerOperationType.PAYMENT.value:
                # Non-payment credits (RETURN_CREDIT, MANUAL_ADJUSTMENT_CREDIT) reduce oldest charges FIFO
                unallocated_credits = _q2(unallocated_credits + abs(e.amount_signed))

        buckets = {b: Decimal("0.00") for b in AgingBucket}
        max_days = 0
        for charge, rem in open_charges:
            if unallocated_credits > Decimal("0.00"):
                consume = min(rem, unallocated_credits)
                rem = _q2(rem - consume)
                unallocated_credits = _q2(unallocated_credits - consume)
            if rem <= Decimal("0.00"):
                continue
            bucket, days = classify_aging_bucket(charge.due_date or charge.effective_date, ref_date)
            buckets[bucket] = _q2(buckets[bucket] + rem)
            if days > max_days:
                max_days = days

        total_overdue = _q2(
            buckets[AgingBucket.OVERDUE_1_7]
            + buckets[AgingBucket.OVERDUE_8_14]
            + buckets[AgingBucket.OVERDUE_15_30]
            + buckets[AgingBucket.OVERDUE_31_PLUS]
        )
        _, wa_url = build_whatsapp_reminder_url(
            phone=c.whatsapp or c.phone,
            shop_name=c.shop_name,
            debt_amount=max(Decimal("0.00"), balance),
            overdue_days=max_days,
            locale=getattr(c, "locale", "ru"),
        )
        results.append(
            CustomerAgingRow(
                customer_id=c.id,
                shop_name=c.shop_name,
                contact_person=c.contact_person,
                phone=c.phone,
                whatsapp=c.whatsapp,
                balance=balance,
                advance_balance=advance,
                not_due=buckets[AgingBucket.NOT_DUE],
                overdue_1_7=buckets[AgingBucket.OVERDUE_1_7],
                overdue_8_14=buckets[AgingBucket.OVERDUE_8_14],
                overdue_15_30=buckets[AgingBucket.OVERDUE_15_30],
                overdue_31_plus=buckets[AgingBucket.OVERDUE_31_PLUS],
                total_overdue=total_overdue,
                max_days_overdue=max_days,
                whatsapp_reminder_url=wa_url,
            )
        )
    return results


async def evaluate_credit_control(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    order_total: Decimal,
    as_of_date: date | None = None,
) -> CreditCheckResult:
    cs = (
        await db.execute(
            select(CustomerCreditSettings).where(
                CustomerCreditSettings.tenant_id == tenant_id,
                CustomerCreditSettings.customer_id == customer_id,
            )
        )
    ).scalar_one_or_none()

    aging_rows = await compute_ar_aging(
        db, tenant_id=tenant_id, customer_id=customer_id, as_of_date=as_of_date
    )
    current_balance = aging_rows[0].balance if aging_rows else Decimal("0.00")
    max_days = aging_rows[0].max_days_overdue if aging_rows else 0
    projected = _q2(current_balance + order_total)

    if cs is None:
        return CreditCheckResult(
            allowed=True,
            requires_approval=False,
            policy=CreditPolicy.WARN_ONLY.value,
            current_balance=current_balance,
            projected_balance=projected,
            credit_limit=None,
            max_days_overdue=max_days,
            violations=[],
        )

    violations: list[str] = []
    if cs.credit_limit > Decimal("0.00") and projected > cs.credit_limit:
        violations.append(
            f"Projected balance {projected} KZT exceeds credit limit {cs.credit_limit} KZT"
        )
    if max_days > 0 and cs.credit_policy != CreditPolicy.WARN_ONLY.value:
        violations.append(
            f"Customer has overdue debt of {max_days} days"
        )

    if not violations:
        return CreditCheckResult(
            allowed=True,
            requires_approval=False,
            policy=cs.credit_policy,
            current_balance=current_balance,
            projected_balance=projected,
            credit_limit=cs.credit_limit,
            max_days_overdue=max_days,
            violations=[],
        )

    if cs.credit_policy == CreditPolicy.BLOCK_ORDER.value:
        return CreditCheckResult(
            allowed=False,
            requires_approval=False,
            policy=cs.credit_policy,
            current_balance=current_balance,
            projected_balance=projected,
            credit_limit=cs.credit_limit,
            max_days_overdue=max_days,
            violations=violations,
        )
    if cs.credit_policy == CreditPolicy.REQUIRE_MANAGER_APPROVAL.value:
        return CreditCheckResult(
            allowed=True,
            requires_approval=True,
            policy=cs.credit_policy,
            current_balance=current_balance,
            projected_balance=projected,
            credit_limit=cs.credit_limit,
            max_days_overdue=max_days,
            violations=violations,
        )
    return CreditCheckResult(
        allowed=True,
        requires_approval=False,
        policy=cs.credit_policy,
        current_balance=current_balance,
        projected_balance=projected,
        credit_limit=cs.credit_limit,
        max_days_overdue=max_days,
        violations=violations,
    )


async def generate_overdue_reminders(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    as_of_date: date | None = None,
) -> list[Notification]:
    rows = await compute_ar_aging(db, tenant_id=tenant_id, as_of_date=as_of_date)
    created: list[Notification] = []
    for r in rows:
        if r.total_overdue <= Decimal("0.00"):
            continue
        cust = (
            await db.execute(
                select(Customer).where(Customer.tenant_id == tenant_id, Customer.id == r.customer_id)
            )
        ).scalar_one()
        body, wa_url = build_whatsapp_reminder_url(
            phone=r.whatsapp or r.phone,
            shop_name=r.shop_name,
            debt_amount=r.total_overdue,
            overdue_days=r.max_days_overdue,
            locale=getattr(cust, "locale", "ru"),
        )
        notif = Notification(
            tenant_id=tenant_id,
            customer_id=r.customer_id,
            channel=NotificationChannel.WHATSAPP_LINK.value,
            notification_type="DEBT_REMINDER",
            locale=getattr(cust, "locale", "ru"),
            title=f"Просрочка: {r.shop_name} ({r.total_overdue} ₸)",
            body=body,
            whatsapp_url=wa_url,
            status=NotificationStatus.PENDING.value,
        )
        db.add(notif)
        created.append(notif)
    await db.commit()
    for n in created:
        await db.refresh(n)
    return created
