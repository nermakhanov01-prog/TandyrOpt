from __future__ import annotations

from datetime import UTC, date, datetime, time
from decimal import Decimal
from types import SimpleNamespace

from app.domains.orders.service import compute_delivery_schedule, is_before_cutoff_for_delivery
from app.domains.pricing.models import DiscountPriority
from app.domains.pricing.service import compute_delivery_fee, compute_non_stacking_discount


def test_discount_best_single_never_stacks_and_rounds_half_up() -> None:
    tiers = [
        {"min_total": "20000.00", "percent": "3.00"},
        {"min_total": "50000.00", "percent": "5.00"},
    ]
    # 30,000 * 3% = 900.00 vs fixed 1,200.00 -> BEST_SINGLE picks 1,200.00 (NOT 2,100.00)
    disc, rule = compute_non_stacking_discount(
        items_subtotal=Decimal("30000.00"),
        volume_tiers=tiers,
        fixed_discount_amount=Decimal("1200.00"),
        discount_priority=DiscountPriority.BEST_SINGLE,
    )
    assert disc == Decimal("1200.00")
    assert rule == "FIXED"

    # 60,000 * 5% = 3,000.00 vs fixed 1,200.00 -> BEST_SINGLE picks 3,000.00 (NOT 4,200.00)
    disc2, rule2 = compute_non_stacking_discount(
        items_subtotal=Decimal("60000.00"),
        volume_tiers=tiers,
        fixed_discount_amount=Decimal("1200.00"),
        discount_priority=DiscountPriority.BEST_SINGLE,
    )
    assert disc2 == Decimal("3000.00")
    assert rule2 == "VOLUME_5.00%"

    # Fixed discount never exceeds subtotal
    disc3, _ = compute_non_stacking_discount(
        items_subtotal=Decimal("500.00"),
        volume_tiers=tiers,
        fixed_discount_amount=Decimal("1200.00"),
        discount_priority=DiscountPriority.FIXED_ONLY,
    )
    assert disc3 == Decimal("500.00")

    # VOLUME_ONLY ignores fixed discount
    disc4, rule4 = compute_non_stacking_discount(
        items_subtotal=Decimal("10000.00"),
        volume_tiers=tiers,
        fixed_discount_amount=Decimal("1200.00"),
        discount_priority=DiscountPriority.VOLUME_ONLY,
    )
    assert disc4 == Decimal("0.00")
    assert rule4 == "NONE"

    # ROUND_HALF_UP precision check: 100.05 * 5% = 5.0025 -> 5.00; 100.10 * 5% = 5.005 -> 5.01
    disc5, _ = compute_non_stacking_discount(
        items_subtotal=Decimal("100.10"),
        volume_tiers=[{"min_total": "10.00", "percent": "5.00"}],
        fixed_discount_amount=Decimal("0.00"),
        discount_priority=DiscountPriority.VOLUME_ONLY,
    )
    assert disc5 == Decimal("5.01")


def test_delivery_fee_and_free_threshold() -> None:
    fee, remaining = compute_delivery_fee(
        items_subtotal=Decimal("12000.00"),
        delivery_fee_rule=Decimal("1500.00"),
        free_delivery_threshold=Decimal("15000.00"),
    )
    assert fee == Decimal("1500.00")
    assert remaining == Decimal("3000.00")

    fee_free, rem_free = compute_delivery_fee(
        items_subtotal=Decimal("15000.00"),
        delivery_fee_rule=Decimal("1500.00"),
        free_delivery_threshold=Decimal("15000.00"),
    )
    assert fee_free == Decimal("0.00")
    assert rem_free == Decimal("0.00")


def test_cutoff_boundary_in_asia_almaty() -> None:
    settings = SimpleNamespace(
        timezone="Asia/Almaty",
        order_cutoff_time=time(21, 0, 0),
        cutoff_lead_days=1,
    )
    # 20:59:59 Asia/Almaty (UTC+5) == 15:59:59 UTC on 2026-06-10
    before_cutoff = datetime(2026, 6, 10, 15, 59, 59, tzinfo=UTC)
    biz, earliest, _, _, _ = compute_delivery_schedule(settings, now_utc=before_cutoff)
    assert biz == date(2026, 6, 10)
    assert earliest == date(2026, 6, 11)
    assert is_before_cutoff_for_delivery(settings, date(2026, 6, 11), now_utc=before_cutoff) is True

    # 21:00:00 Asia/Almaty == 16:00:00 UTC -> earliest shifts to 2026-06-12
    at_cutoff = datetime(2026, 6, 10, 16, 0, 0, tzinfo=UTC)
    biz2, earliest2, _, _, _ = compute_delivery_schedule(settings, now_utc=at_cutoff)
    assert biz2 == date(2026, 6, 10)
    assert earliest2 == date(2026, 6, 12)
    assert is_before_cutoff_for_delivery(settings, date(2026, 6, 11), now_utc=at_cutoff) is False
    assert is_before_cutoff_for_delivery(settings, date(2026, 6, 12), now_utc=at_cutoff) is True
