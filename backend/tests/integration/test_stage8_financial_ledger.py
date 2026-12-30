from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.finance.models import FinancialLedgerEntry, LedgerOperationType
from app.domains.finance.service import post_ledger_entry
from app.domains.tenants.models import Tenant, TenantSettings
from app.main import create_app


async def _setup_tenant() -> dict:
    factory = get_session_factory()
    slug = f"stage8-{uuid.uuid4().hex[:8]}"
    async with factory() as db:
        tenant = Tenant(slug=slug, name=f"Bakery {slug}")
        db.add(tenant)
        await db.flush()
        db.add(TenantSettings(tenant_id=tenant.id))
        email = f"owner-{slug}@test.kz"
        pwd = "Password123!"
        u = User(email=email, full_name="Owner", password_hash=hash_password(pwd))
        db.add(u)
        await db.flush()
        db.add(TenantMembership(tenant_id=tenant.id, user_id=u.id, role=Role.OWNER.value))
        await db.commit()
        return {"tenant_id": tenant.id, "slug": slug, "email": email, "pwd": pwd}


@pytest.fixture
async def api_client():
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    await close_db()


@pytest.mark.asyncio
async def test_financial_ledger_immutability_trigger_full_lifecycle_cash_custody_reversal_and_concurrency(
    api_client: AsyncClient,
) -> None:
    ctx = await _setup_tenant()
    csrf = (
        await api_client.post(
            "/v1/auth/login",
            json={"email": ctx["email"], "password": ctx["pwd"], "tenant_slug": ctx["slug"]},
        )
    ).json()["csrf_token"]

    cat = (
        await api_client.post(
            "/v1/admin/product-categories",
            headers={"X-CSRF-Token": csrf},
            json={"slug": "bread", "name_ru": "Хлеб", "name_kk": "Нан"},
        )
    ).json()
    prod = (
        await api_client.post(
            "/v1/admin/products",
            headers={"X-CSRF-Token": csrf},
            json={
                "category_id": cat["id"],
                "sku": "FIN-S8",
                "name_ru": "Лепешка",
                "name_kk": "Нан",
                "unit": "PIECE",
                "qty_precision": 0,
                "base_price": "200.00",
                "min_order_qty": "10",
                "qty_step": "10",
            },
        )
    ).json()
    cust = (
        await api_client.post(
            "/v1/admin/customers",
            headers={"X-CSRF-Token": csrf},
            json={
                "shop_name": "Магазин ФинТест",
                "contact_person": "Нурлан",
                "phone": "+77018880001",
                "locations": [{"label": "Т1", "address": "ул. Абая 8"}],
            },
        )
    ).json()
    drv = (
        await api_client.post(
            "/v1/admin/drivers",
            headers={"X-CSRF-Token": csrf},
            json={"full_name": "Водитель Касса", "phone": "+77018880002"},
        )
    ).json()

    dd = (datetime.now(UTC).date() + timedelta(days=2)).isoformat()
    order = (
        await api_client.post(
            "/v1/admin/orders",
            headers={"X-CSRF-Token": csrf},
            json={
                "customer_id": cust["id"],
                "customer_location_id": cust["locations"][0]["id"],
                "delivery_date": dd,
                "payment_method": "CASH",
                "auto_confirm": True,
                "items": [{"product_id": prod["id"], "qty": "40"}],  # 8000 KZT
            },
        )
    ).json()

    # Produce -> Complete -> Dispatch -> Deliver FULL (posts +8000 DELIVERY_CHARGE)
    plan = (
        await api_client.post(
            "/v1/admin/production/plans/generate",
            headers={"X-CSRF-Token": csrf},
            json={"delivery_date": dd},
        )
    ).json()
    await api_client.post(
        f"/v1/admin/production/plans/{plan['id']}/batches",
        headers={"X-CSRF-Token": csrf},
        json={"product_id": prod["id"], "produced_qty": "40", "defect_qty": "0"},
    )
    await api_client.post(
        f"/v1/admin/production/plans/{plan['id']}/complete",
        headers={"X-CSRF-Token": csrf},
    )
    disp = (
        await api_client.post(
            "/v1/admin/dispatches",
            headers={"X-CSRF-Token": csrf},
            json={"delivery_date": dd, "driver_id": drv["id"], "order_ids": [order["id"]]},
        )
    ).json()
    dlv = (
        await api_client.post(
            "/v1/driver/deliveries",
            headers={"X-CSRF-Token": csrf},
            json={"dispatch_id": disp["id"], "order_id": order["id"], "status": "DELIVERED_FULL"},
        )
    ).json()

    bal1 = (await api_client.get(f"/v1/admin/customers/{cust['id']}/balance")).json()
    assert Decimal(bal1["balance"]) == Decimal("8000.00")

    # Approved Return of 5 pcs (1000 KZT) -> posts -1000 RETURN_CREDIT -> balance = 7000
    ret = (
        await api_client.post(
            "/v1/admin/returns",
            headers={"X-CSRF-Token": csrf},
            json={
                "delivery_id": dlv["id"],
                "return_type": "PRIOR_DELIVERY",
                "reason": "Брак",
                "items": [
                    {"delivery_item_id": dlv["items"][0]["id"], "returned_qty": "5", "condition": "DAMAGED"}
                ],
            },
        )
    ).json()
    await api_client.post(
        f"/v1/admin/returns/{ret['id']}/approve",
        headers={"X-CSRF-Token": csrf},
    )
    bal2 = (await api_client.get(f"/v1/admin/customers/{cust['id']}/balance")).json()
    assert Decimal(bal2["balance"]) == Decimal("7000.00")

    # Stage 1 Cash Custody: Driver collects 5000 KZT cash -> customer debt drops to 2000 KZT
    cc = await api_client.post(
        "/v1/admin/cash-collections",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": f"cc-{uuid.uuid4().hex}"},
        json={
            "driver_id": drv["id"],
            "dispatch_id": disp["id"],
            "customer_id": cust["id"],
            "order_id": order["id"],
            "amount": "5000.00",
        },
    )
    assert cc.status_code == 201, cc.text
    # Driver cash stays PENDING until finance confirms it
    bal_pending = (await api_client.get(f"/v1/admin/customers/{cust['id']}/balance")).json()
    assert Decimal(bal_pending["balance"]) == Decimal("7000.00")
    confirmed = await api_client.post(
        f"/v1/admin/payments/{cc.json()['payment_id']}/confirm", headers={"X-CSRF-Token": csrf}
    )
    assert confirmed.status_code == 200, confirmed.text
    bal3 = (await api_client.get(f"/v1/admin/customers/{cust['id']}/balance")).json()
    assert Decimal(bal3["balance"]) == Decimal("2000.00")
    ledger_count_before_handover = bal3["entry_count"]

    # Stage 2/3 Cash Custody: Driver hands over 4800 (discrepancy -200) -> MUST NOT touch financial_ledger!
    ho = await api_client.post(
        "/v1/admin/cash-handovers",
        headers={"X-CSRF-Token": csrf},
        json={"driver_id": drv["id"], "actual_amount": "4800.00", "notes": "Недостача 200 тенге"},
    )
    assert ho.status_code == 201, ho.text
    assert Decimal(ho.json()["expected_amount"]) == Decimal("5000.00")
    assert Decimal(ho.json()["discrepancy_amount"]) == Decimal("-200.00")

    bal4 = (await api_client.get(f"/v1/admin/customers/{cust['id']}/balance")).json()
    assert Decimal(bal4["balance"]) == Decimal("2000.00")
    assert bal4["entry_count"] == ledger_count_before_handover

    # Pending payment -> confirm -> balance drops to 0; then reverse -> balance back to 2000; double reverse -> 409
    pay_pend = (
        await api_client.post(
            "/v1/admin/payments",
            headers={"X-CSRF-Token": csrf},
            json={
                "customer_id": cust["id"],
                "method": "KASPI_TRANSFER",
                "amount": "2000.00",
                "auto_confirm": False,
            },
        )
    ).json()
    assert Decimal((await api_client.get(f"/v1/admin/customers/{cust['id']}/balance")).json()["balance"]) == Decimal("2000.00")

    await api_client.post(
        f"/v1/admin/payments/{pay_pend['id']}/confirm",
        headers={"X-CSRF-Token": csrf},
    )
    assert Decimal((await api_client.get(f"/v1/admin/customers/{cust['id']}/balance")).json()["balance"]) == Decimal("0.00")

    ledger_entries = (await api_client.get(f"/v1/admin/ledger?customer_id={cust['id']}")).json()
    pay_entry = next(e for e in ledger_entries if e["payment_id"] == pay_pend["id"])

    rev1 = await api_client.post(
        f"/v1/admin/ledger/{pay_entry['id']}/reverse",
        headers={"X-CSRF-Token": csrf},
        json={"reason": "Ошибочный перевод Kaspi"},
    )
    assert rev1.status_code == 200
    assert Decimal((await api_client.get(f"/v1/admin/customers/{cust['id']}/balance")).json()["balance"]) == Decimal("2000.00")

    rev2 = await api_client.post(
        f"/v1/admin/ledger/{pay_entry['id']}/reverse",
        headers={"X-CSRF-Token": csrf},
        json={"reason": "Повторная отмена"},
    )
    assert rev2.status_code == 409

    # Overpayment (advance) + Manual Adjustment Debit/Credit
    await api_client.post(
        "/v1/admin/payments",
        headers={"X-CSRF-Token": csrf},
        json={"customer_id": cust["id"], "method": "BANK_TRANSFER", "amount": "3500.00", "auto_confirm": True},
    )
    assert Decimal((await api_client.get(f"/v1/admin/customers/{cust['id']}/balance")).json()["balance"]) == Decimal("-1500.00")

    await api_client.post(
        "/v1/admin/ledger/manual-adjustment",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_id": cust["id"],
            "operation_type": "MANUAL_ADJUSTMENT_DEBIT",
            "amount": "500.00",
            "reason": "Корректировка по акту сверки",
        },
    )
    assert Decimal((await api_client.get(f"/v1/admin/customers/{cust['id']}/balance")).json()["balance"]) == Decimal("-1000.00")

    # DIRECT SQL IMMUTABILITY TRIGGER PROOF: UPDATE & DELETE MUST RAISE DB ERROR!
    factory = get_session_factory()
    async with factory() as db:
        with pytest.raises(DBAPIError, match="append-only"):
            await db.execute(
                text("UPDATE financial_ledger SET amount_signed = 1.00 WHERE id = :id"),
                {"id": pay_entry["id"]},
            )
        await db.rollback()
        with pytest.raises(DBAPIError, match="append-only"):
            await db.execute(
                text("DELETE FROM financial_ledger WHERE id = :id"),
                {"id": pay_entry["id"]},
            )
        await db.rollback()

    # CONCURRENCY PROOF: 10 parallel ledger writes on same customer -> zero lost updates, strict seq!
    cust_conc = (
        await api_client.post(
            "/v1/admin/customers",
            headers={"X-CSRF-Token": csrf},
            json={
                "shop_name": "Конкурентный Магазин",
                "contact_person": "Тест",
                "phone": "+77018880099",
                "locations": [{"label": "Т1", "address": "ул. Тест 1"}],
            },
        )
    ).json()
    cid = uuid.UUID(cust_conc["id"])

    async def _worker(idx: int) -> None:
        async with factory() as session:
            await post_ledger_entry(
                session,
                tenant_id=ctx["tenant_id"],
                customer_id=cid,
                operation_type=LedgerOperationType.MANUAL_ADJUSTMENT_DEBIT,
                amount_signed=Decimal("100.00"),
                effective_date=datetime.now(UTC).date(),
                reason=f"Parallel write #{idx}",
            )
            await session.commit()

    await asyncio.gather(*[_worker(i) for i in range(10)])

    async with factory() as db:
        rows = (
            await db.execute(
                select(FinancialLedgerEntry)
                .where(
                    FinancialLedgerEntry.tenant_id == ctx["tenant_id"],
                    FinancialLedgerEntry.customer_id == cid,
                )
                .order_by(FinancialLedgerEntry.entry_seq.asc())
            )
        ).scalars().all()
        assert [r.entry_seq for r in rows] == list(range(1, 11))
        assert rows[-1].balance_after == Decimal("1000.00")
        total_sum = (
            await db.execute(
                select(func.sum(FinancialLedgerEntry.amount_signed)).where(
                    FinancialLedgerEntry.tenant_id == ctx["tenant_id"],
                    FinancialLedgerEntry.customer_id == cid,
                )
            )
        ).scalar_one()
        assert total_sum == Decimal("1000.00")
