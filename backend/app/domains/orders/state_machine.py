from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.errors import AppError
from app.domains.auth.models import Role
from app.domains.orders.models import OrderStatus
from app.domains.tenants.models import TenantSettings

# Explicit guarded transition matrix (Spec §14 / DOMAIN_MODEL §3)
ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.DRAFT: {OrderStatus.SUBMITTED, OrderStatus.CANCELLED},
    OrderStatus.SUBMITTED: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED: {OrderStatus.IN_PRODUCTION, OrderStatus.CANCELLED},
    OrderStatus.IN_PRODUCTION: {OrderStatus.READY, OrderStatus.CANCELLED},
    OrderStatus.READY: {OrderStatus.DISPATCHED, OrderStatus.CANCELLED},
    OrderStatus.DISPATCHED: {
        OrderStatus.DELIVERED,
        OrderStatus.PARTIALLY_DELIVERED,
        OrderStatus.CANCELLED,
    },
    OrderStatus.PARTIALLY_DELIVERED: set(),
    OrderStatus.DELIVERED: set(),
    OrderStatus.CANCELLED: set(),
}

# Allowed staff roles per target transition
TRANSITION_ROLES: dict[OrderStatus, set[Role]] = {
    OrderStatus.SUBMITTED: {Role.OWNER, Role.ADMIN, Role.OPERATOR},
    OrderStatus.CONFIRMED: {Role.OWNER, Role.ADMIN, Role.OPERATOR},
    OrderStatus.IN_PRODUCTION: {Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.BAKER},
    OrderStatus.READY: {Role.OWNER, Role.ADMIN, Role.BAKER},
    OrderStatus.DISPATCHED: {Role.OWNER, Role.ADMIN, Role.OPERATOR},
    OrderStatus.DELIVERED: {Role.OWNER, Role.ADMIN, Role.DRIVER},
    OrderStatus.PARTIALLY_DELIVERED: {Role.OWNER, Role.ADMIN, Role.DRIVER},
    OrderStatus.CANCELLED: {Role.OWNER, Role.ADMIN, Role.OPERATOR},
}

# These statuses are only reachable through the dispatch/delivery workflow.
WORKFLOW_ONLY_STATUSES = {OrderStatus.DISPATCHED, OrderStatus.DELIVERED, OrderStatus.PARTIALLY_DELIVERED}
CREDIT_APPROVER_ROLES = {Role.OWNER, Role.ADMIN, Role.ACCOUNTANT}

EDITABLE_BY_ADMIN_STATUSES: set[str] = {
    OrderStatus.DRAFT.value,
    OrderStatus.SUBMITTED.value,
    OrderStatus.CONFIRMED.value,
    OrderStatus.IN_PRODUCTION.value,
}


def validate_transition(
    from_status: OrderStatus | str,
    to_status: OrderStatus | str,
    *,
    actor_role: Role | None = None,
    reason: str | None = None,
) -> tuple[OrderStatus, OrderStatus]:
    src = OrderStatus(from_status)
    dst = OrderStatus(to_status)
    if dst not in ALLOWED_TRANSITIONS[src]:
        raise AppError(
            "INVALID_ORDER_TRANSITION",
            status_code=409,
            detail=f"Cannot transition order from {src.value} to {dst.value}.",
            extra={"from_status": src.value, "to_status": dst.value},
        )
    if actor_role is not None and actor_role not in TRANSITION_ROLES.get(dst, set()):
        raise AppError("FORBIDDEN", status_code=403)
    if dst == OrderStatus.CANCELLED and src != OrderStatus.DRAFT:
        if not reason or len(reason.strip()) < 3:
            raise AppError("REASON_REQUIRED", status_code=422)
    return src, dst


@dataclass(frozen=True, slots=True)
class NightShiftDates:
    order_business_date: date
    production_date: date
    delivery_date: date
    cutoff_deadline_utc: datetime
    is_post_cutoff_now: bool


def compute_night_shift_dates(
    settings: TenantSettings | None,
    *,
    delivery_date: date,
    now_utc: datetime | None = None,
) -> NightShiftDates:
    """Computes business date, night-shift production date, and exact cutoff deadline in tenant TZ.

    For a morning delivery on day D:
    - Night shift starts evening of D - 1 (production_date = D - 1) and bakes across midnight into D.
    - Order cutoff is at `order_cutoff_time` on `D - cutoff_lead_days` in tenant timezone (Asia/Almaty).
    """
    tz_name = settings.timezone if settings else "Asia/Almaty"
    tz = ZoneInfo(tz_name)
    cutoff_time = settings.order_cutoff_time if settings else time(21, 0, 0)
    lead_days = settings.cutoff_lead_days if settings else 1

    now = now_utc or datetime.now(UTC)
    now_local = now.astimezone(tz)
    business_date = now_local.date()

    cutoff_day = delivery_date - timedelta(days=lead_days)
    cutoff_local = datetime.combine(cutoff_day, cutoff_time, tzinfo=tz)
    cutoff_utc = cutoff_local.astimezone(UTC)

    return NightShiftDates(
        order_business_date=business_date,
        production_date=delivery_date - timedelta(days=1),
        delivery_date=delivery_date,
        cutoff_deadline_utc=cutoff_utc,
        is_post_cutoff_now=now >= cutoff_utc,
    )
