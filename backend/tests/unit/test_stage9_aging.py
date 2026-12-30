from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.domains.finance.ar_service import (
    AgingBucket,
    build_whatsapp_reminder_url,
    classify_aging_bucket,
)


def test_aging_bucket_exact_day_boundaries() -> None:
    as_of = date(2026, 6, 30)
    # Future due date (-5 days) -> NOT_DUE
    assert classify_aging_bucket(date(2026, 7, 5), as_of) == (AgingBucket.NOT_DUE, 0)
    # Exact due date (0 days) -> NOT_DUE
    assert classify_aging_bucket(date(2026, 6, 30), as_of) == (AgingBucket.NOT_DUE, 0)
    # 1 day & 7 days -> OVERDUE_1_7
    assert classify_aging_bucket(date(2026, 6, 29), as_of) == (AgingBucket.OVERDUE_1_7, 1)
    assert classify_aging_bucket(date(2026, 6, 23), as_of) == (AgingBucket.OVERDUE_1_7, 7)
    # 8 days & 14 days -> OVERDUE_8_14
    assert classify_aging_bucket(date(2026, 6, 22), as_of) == (AgingBucket.OVERDUE_8_14, 8)
    assert classify_aging_bucket(date(2026, 6, 16), as_of) == (AgingBucket.OVERDUE_8_14, 14)
    # 15 days & 30 days -> OVERDUE_15_30
    assert classify_aging_bucket(date(2026, 6, 15), as_of) == (AgingBucket.OVERDUE_15_30, 15)
    assert classify_aging_bucket(date(2026, 5, 31), as_of) == (AgingBucket.OVERDUE_15_30, 30)
    # 31 days -> OVERDUE_31_PLUS
    assert classify_aging_bucket(date(2026, 5, 30), as_of) == (AgingBucket.OVERDUE_31_PLUS, 31)


def test_whatsapp_reminder_url_ru_and_kk() -> None:
    txt_ru, url_ru = build_whatsapp_reminder_url(
        phone="+7 (701) 111-22-33",
        shop_name="Береке",
        debt_amount=Decimal("15000.00"),
        overdue_days=10,
        locale="ru",
    )
    assert "15000.00" in txt_ru
    assert url_ru.startswith("https://wa.me/77011112233?text=")

    txt_kk, url_kk = build_whatsapp_reminder_url(
        phone="+77011112233",
        shop_name="Береке",
        debt_amount=Decimal("15000.00"),
        overdue_days=10,
        locale="kk",
    )
    assert "берешек" in txt_kk
    assert url_kk.startswith("https://wa.me/77011112233?text=")


def test_open_charges_matches_full_plan():
    import random
    import uuid
    from datetime import UTC, date, datetime, timedelta
    from decimal import Decimal
    from types import SimpleNamespace

    from app.domains.finance.allocation import open_charges, plan_allocations

    rnd = random.Random(7)
    base = date(2026, 1, 1)
    for _ in range(50):
        entries = []
        for i in range(30):
            amt = Decimal(rnd.randint(1, 500)) * (1 if rnd.random() < 0.6 else -1)
            d = base + timedelta(days=rnd.randint(0, 20))
            entries.append(SimpleNamespace(id=uuid.uuid4(), amount_signed=amt, effective_date=d,
                                           due_date=d + timedelta(days=rnd.randint(0, 5)) if amt > 0 else None,
                                           created_at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=i),
                                           operation_type="DELIVERY_CHARGE" if amt > 0 else "PAYMENT",
                                           reversed_entry_id=None))
        assert open_charges(entries) == plan_allocations(entries)[1]
