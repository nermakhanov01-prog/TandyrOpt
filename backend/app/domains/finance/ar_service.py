from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import tenant_today
from app.domains.customers.models import CreditPolicy, Customer, CustomerCreditSettings
from app.domains.finance.allocation import charge_due, explicit_map, open_charges
from app.domains.finance.models import FinancialLedgerEntry, Payment
from app.domains.orders.models import Order, OrderStatus
from app.domains.tenants.models import TenantSettings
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


def build_whatsapp_message(kind: str, *, phone: str, shop_name: str, amount: Decimal, locale: str,
                           due: date | None = None, days: int = 0) -> tuple[str, str]:
    if kind == "DEBT_REMINDER":
        return build_whatsapp_reminder_url(phone=phone, shop_name=shop_name, debt_amount=amount,
                                           overdue_days=days, locale=locale)
    due_s = due.strftime("%d.%m.%Y") if due else ""
    templates = {
        "DUE_SOON": {
            "ru": f"Здравствуйте! Напоминаем, что {due_s} наступает срок оплаты по магазину «{shop_name}» на сумму {amount} ₸.",
            "kk": f"Сәлеметсіз бе! «{shop_name}» дүкені бойынша {amount} ₸ төлем мерзімі {due_s} күні екенін еске саламыз.",
        },
        "LIMIT_EXCEEDED": {
            "ru": f"Здравствуйте! По магазину «{shop_name}» превышен кредитный лимит. Текущая задолженность {amount} ₸.",
            "kk": f"Сәлеметсіз бе! «{shop_name}» дүкені бойынша несие лимиті асып кетті. Ағымдағы берешек {amount} ₸.",
        },
        "NO_ORDER": {
            "ru": f"Здравствуйте! Мы не получили заказ от магазина «{shop_name}» на {due_s}. Оформите заказ по вашей ссылке.",
            "kk": f"Сәлеметсіз бе! «{shop_name}» дүкенінен {due_s} күнге тапсырыс түспеді. Сілтеме арқылы тапсырыс беріңіз.",
        },
    }
    text = templates[kind]["kk" if locale == "kk" else "ru"]
    digits = "".join(ch for ch in phone if ch.isdigit())
    return text, (f"https://wa.me/{digits}?text={quote(text)}" if digits else "")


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
    credit_limit: Decimal = Decimal("0.00")
    available_credit: Decimal = Decimal("0.00")
    credit_policy: str = CreditPolicy.WARN_ONLY.value
    override_until: datetime | None = None
    earliest_unpaid_date: date | None = None
    next_due_date: date | None = None
    next_due_amount: Decimal = Decimal("0.00")
    locale: str = "ru"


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
    today = await tenant_today(db, tenant_id)
    ref_date = as_of_date or today
    cust_stmt = select(Customer).where(Customer.tenant_id == tenant_id)
    if customer_id is not None:
        cust_stmt = cust_stmt.where(Customer.id == customer_id)
    customers = list((await db.execute(cust_stmt.order_by(Customer.shop_name.asc()))).scalars().all())
    if not customers:
        return []

    default_locale = (
        await db.execute(select(TenantSettings.default_locale).where(TenantSettings.tenant_id == tenant_id))
    ).scalar_one_or_none() or "ru"

    cids = [c.id for c in customers]
    L = FinancialLedgerEntry
    scope = [L.tenant_id == tenant_id]
    if customer_id is not None:
        scope.append(L.customer_id == customer_id)
    if as_of_date is not None and as_of_date < today:
        scope.append(L.effective_date <= as_of_date)
    balances = dict((await db.execute(select(L.customer_id, func.sum(L.amount_signed)).where(*scope)
                                      .group_by(L.customer_id))).all())
    # Only customers with a positive balance can have open charges.
    debtors = [cid for cid, bal in balances.items() if bal > 0]
    entries = []
    if debtors:
        entries = (
            await db.execute(
                select(L.id, L.customer_id, L.operation_type, L.amount_signed, L.effective_date, L.due_date,
                       L.created_at, L.payment_id, L.reversed_entry_id)
                .where(*scope, L.customer_id.in_(debtors))
            )
        ).all()
    explicit_rows: dict = {}
    if debtors:
        explicit_rows = dict(
            (
                await db.execute(
                    select(Payment.id, Payment.explicit_allocations).where(
                        Payment.tenant_id == tenant_id,
                        Payment.customer_id.in_(debtors),
                        Payment.explicit_allocations.is_not(None),
                    )
                )
            ).all()
        )
    credit_rows = {
        cs.customer_id: cs
        for cs in (
            await db.execute(
                select(CustomerCreditSettings).where(
                    CustomerCreditSettings.tenant_id == tenant_id, CustomerCreditSettings.customer_id.in_(cids)
                )
            )
        ).scalars().all()
    }

    entries_by_cust: dict[uuid.UUID, list[FinancialLedgerEntry]] = {c.id: [] for c in customers}
    for e in entries:
        entries_by_cust[e.customer_id].append(e)

    results: list[CustomerAgingRow] = []
    for c in customers:
        c_entries = entries_by_cust[c.id]
        balance = _q2(Decimal(balances.get(c.id, 0)))
        advance = _q2(abs(balance)) if balance < Decimal("0.00") else Decimal("0.00")
        pending = open_charges(c_entries, explicit_map(c_entries, explicit_rows)) if c_entries else []

        buckets = {b: Decimal("0.00") for b in AgingBucket}
        max_days = 0
        next_due: date | None = None
        next_amt = Decimal("0.00")
        for charge, rem in pending:
            due = charge_due(charge)
            bucket, days = classify_aging_bucket(due, ref_date)
            buckets[bucket] = _q2(buckets[bucket] + rem)
            max_days = max(max_days, days)
            if due >= ref_date:
                if next_due is None:
                    next_due = due
                if due == next_due:
                    next_amt = _q2(next_amt + rem)

        total_overdue = _q2(sum((v for k, v in buckets.items() if k != AgingBucket.NOT_DUE), Decimal("0.00")))
        locale = c.locale or default_locale
        _, wa_url = build_whatsapp_reminder_url(
            phone=c.whatsapp or c.phone, shop_name=c.shop_name,
            debt_amount=total_overdue if total_overdue > 0 else max(Decimal("0.00"), balance),
            overdue_days=max_days, locale=locale,
        )
        cs = credit_rows.get(c.id)
        limit = _q2(cs.credit_limit) if cs else Decimal("0.00")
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
                credit_limit=limit,
                available_credit=_q2(max(Decimal("0.00"), limit - max(Decimal("0.00"), balance))),
                credit_policy=cs.credit_policy if cs else CreditPolicy.WARN_ONLY.value,
                override_until=cs.override_until if cs else None,
                earliest_unpaid_date=min((ch.effective_date for ch, _ in pending), default=None),
                next_due_date=next_due,
                next_due_amount=next_amt,
                locale=locale,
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

    aging_rows = await compute_ar_aging(db, tenant_id=tenant_id, customer_id=customer_id, as_of_date=as_of_date)
    current_balance = aging_rows[0].balance if aging_rows else Decimal("0.00")
    max_days = aging_rows[0].max_days_overdue if aging_rows else 0
    projected = _q2(current_balance + order_total)

    policy = cs.credit_policy if cs else CreditPolicy.WARN_ONLY.value
    violations: list[str] = []
    if cs is not None:
        if cs.credit_limit > Decimal("0.00") and projected > cs.credit_limit:
            violations.append(f"Projected balance {projected} KZT exceeds credit limit {cs.credit_limit} KZT")
        if max_days > 0 and policy != CreditPolicy.WARN_ONLY.value:
            violations.append(f"Customer has overdue debt of {max_days} days")

    override_active = bool(cs and cs.override_until and cs.override_until > datetime.now(UTC))
    enforce = bool(violations) and not override_active
    return CreditCheckResult(
        allowed=not (enforce and policy == CreditPolicy.BLOCK_ORDER.value),
        requires_approval=enforce and policy == CreditPolicy.REQUIRE_MANAGER_APPROVAL.value,
        policy=policy,
        current_balance=current_balance,
        projected_balance=projected,
        credit_limit=cs.credit_limit if cs else None,
        max_days_overdue=max_days,
        violations=violations,
    )


_TITLES = {
    "DEBT_REMINDER": ("Просрочка", "Мерзімі өткен берешек"),
    "DUE_SOON": ("Скоро срок оплаты", "Төлем мерзімі жақын"),
    "LIMIT_EXCEEDED": ("Превышен лимит", "Лимит асып кетті"),
    "NO_ORDER": ("Нет заказа", "Тапсырыс жоқ"),
}


async def _store_reminder(db: AsyncSession, tenant_id: uuid.UUID, r: CustomerAgingRow, kind: str,
                          ref: date, amount: Decimal, due: date | None = None) -> Notification | None:
    body, wa_url = build_whatsapp_message(
        kind, phone=r.whatsapp or r.phone, shop_name=r.shop_name, amount=amount,
        locale=r.locale, due=due, days=r.max_days_overdue,
    )
    title = _TITLES[kind][1 if r.locale == "kk" else 0]
    nid = uuid.uuid4()
    inserted = (
        await db.execute(
            pg_insert(Notification)
            .values(
                id=nid, tenant_id=tenant_id, customer_id=r.customer_id,
                channel=NotificationChannel.WHATSAPP_LINK.value, notification_type=kind, locale=r.locale,
                title=f"{title}: {r.shop_name}"[:200], body=body, whatsapp_url=wa_url,
                dedupe_key=f"{kind}:{r.customer_id}:{ref.isoformat()}",
                status=NotificationStatus.PENDING.value, created_at=datetime.now(UTC),
            )
            .on_conflict_do_nothing()
            .returning(Notification.id)
        )
    ).scalar_one_or_none()
    if inserted is None:
        return None
    return await db.get(Notification, nid)


async def generate_overdue_reminders(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    as_of_date: date | None = None,
    include_all: bool = False,
) -> list[Notification]:
    ref = as_of_date or await tenant_today(db, tenant_id)
    rows = await compute_ar_aging(db, tenant_id=tenant_id, as_of_date=as_of_date)
    created: list[Notification] = []

    async def add(r: CustomerAgingRow, kind: str, amount: Decimal, due: date | None = None) -> None:
        n = await _store_reminder(db, tenant_id, r, kind, ref, amount, due)
        if n is not None:
            created.append(n)

    missing: set[uuid.UUID] = set()
    target = ref + timedelta(days=1)
    if include_all:
        active = set(
            (await db.execute(select(Customer.id).where(
                Customer.tenant_id == tenant_id, Customer.is_active.is_(True), Customer.archived_at.is_(None)
            ))).scalars().all()
        )
        ordered = set(
            (await db.execute(select(Order.customer_id).where(
                Order.tenant_id == tenant_id, Order.delivery_date == target,
                Order.status != OrderStatus.CANCELLED.value,
            ))).scalars().all()
        )
        missing = active - ordered

    for r in rows:
        if r.total_overdue > Decimal("0.00"):
            await add(r, "DEBT_REMINDER", r.total_overdue)
        if not include_all:
            continue
        if r.next_due_date is not None and (r.next_due_date - ref).days <= 2:
            await add(r, "DUE_SOON", r.next_due_amount, r.next_due_date)
        if r.credit_limit > 0 and r.balance > r.credit_limit:
            await add(r, "LIMIT_EXCEEDED", r.balance)
        if r.customer_id in missing:
            await add(r, "NO_ORDER", Decimal("0.00"), target)
    await db.commit()
    return created
