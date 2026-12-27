from __future__ import annotations

from datetime import UTC, date, datetime, time
from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.domains.auth.models import Role
from app.domains.orders.models import OrderStatus
from app.domains.orders.state_machine import compute_night_shift_dates, validate_transition


def test_order_state_machine_valid_and_invalid_transitions() -> None:
    assert validate_transition(OrderStatus.SUBMITTED, OrderStatus.CONFIRMED, actor_role=Role.OPERATOR) == (
        OrderStatus.SUBMITTED,
        OrderStatus.CONFIRMED,
    )
    assert validate_transition(OrderStatus.CONFIRMED, OrderStatus.IN_PRODUCTION, actor_role=Role.BAKER) == (
        OrderStatus.CONFIRMED,
        OrderStatus.IN_PRODUCTION,
    )
    # Skipping IN_PRODUCTION/READY/DISPATCHED directly to DELIVERED must fail
    with pytest.raises(AppError) as exc:
        validate_transition(OrderStatus.SUBMITTED, OrderStatus.DELIVERED, actor_role=Role.OWNER)
    assert exc.value.code == "INVALID_ORDER_TRANSITION"

    # Terminal DELIVERED cannot transition to CANCELLED
    with pytest.raises(AppError) as exc2:
        validate_transition(OrderStatus.DELIVERED, OrderStatus.CANCELLED, actor_role=Role.OWNER, reason="mistake")
    assert exc2.value.code == "INVALID_ORDER_TRANSITION"

    # Cancelling SUBMITTED requires reason
    with pytest.raises(AppError) as exc3:
        validate_transition(OrderStatus.SUBMITTED, OrderStatus.CANCELLED, actor_role=Role.ADMIN, reason="")
    assert exc3.value.code == "REASON_REQUIRED"

    # Baker cannot confirm order
    with pytest.raises(AppError) as exc4:
        validate_transition(OrderStatus.SUBMITTED, OrderStatus.CONFIRMED, actor_role=Role.BAKER)
    assert exc4.value.code == "FORBIDDEN"


def test_night_shift_rollover_across_midnight_asia_almaty() -> None:
    settings = SimpleNamespace(
        timezone="Asia/Almaty",
        order_cutoff_time=time(21, 0, 0),
        cutoff_lead_days=1,
    )
    # 2026-06-10 20:59:59 Asia/Almaty (15:59:59 UTC) -> BEFORE cutoff for delivery 2026-06-11
    pre = compute_night_shift_dates(
        settings,
        delivery_date=date(2026, 6, 11),
        now_utc=datetime(2026, 6, 10, 15, 59, 59, tzinfo=UTC),
    )
    assert pre.order_business_date == date(2026, 6, 10)
    assert pre.production_date == date(2026, 6, 10)
    assert pre.is_post_cutoff_now is False

    # 2026-06-10 21:00:00 Asia/Almaty (16:00:00 UTC) -> POST cutoff for delivery 2026-06-11
    post = compute_night_shift_dates(
        settings,
        delivery_date=date(2026, 6, 11),
        now_utc=datetime(2026, 6, 10, 16, 0, 0, tzinfo=UTC),
    )
    assert post.is_post_cutoff_now is True

    # Midnight rollover: 2026-06-11 01:30:00 Asia/Almaty (2026-06-10 20:30:00 UTC)
    midnight = compute_night_shift_dates(
        settings,
        delivery_date=date(2026, 6, 11),
        now_utc=datetime(2026, 6, 10, 20, 30, 0, tzinfo=UTC),
    )
    assert midnight.order_business_date == date(2026, 6, 11)
    assert midnight.production_date == date(2026, 6, 10)
    assert midnight.is_post_cutoff_now is True
