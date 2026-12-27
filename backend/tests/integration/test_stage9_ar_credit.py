from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.customers.models import CreditPolicy, CustomerCreditSettings
from app.domains.finance.ar_service import evaluate_credit_control
from app.domains.finance.models import LedgerOperationType
from app.domains.finance.service import post_ledger_entry
from app.domains.tenants.models import Tenant, TenantSettings
from app.main import create_app


async def _setup_tenant() -> dict:
    factory = get_session_factory()
    slug = f"stage9-{uuid.uuid4().hex[:8]}"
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
async def test_fifo_aging_credit_policies_and_reminders(api_client: AsyncClient) -> None:
    ctx = await _setup_tenant()
    csrf = (
        await api_client.post(
            "/v1/auth/login",
            json={"email": ctx["email"], "password": ctx["pwd"], "tenant_slug": ctx["slug"]},
        )
    ).json()["csrf_token"]

    cust = (
        await api_client.post(
            "/v1/admin/customers",
            headers={"X-CSRF-Token": csrf},
            json={
                "shop_name": "Магазин Просрочка",
                "contact_person": "Серик",
                "phone": "+77017770001",
                "whatsapp": "+77017770001",
                "locations": [{"label": "Т1", "address": "ул. Абая 9"}],
            },
        )
    ).json()
    cid = uuid.UUID(cust["id"])

    # Seed 3 charges with different due dates relative to as_of = 2026-06-30:
    # 1) 10000 due 2026-05-20 (41 days overdue -> OVERDUE_31_PLUS)
    # 2) 5000 due 2026-06-20 (10 days overdue -> OVERDUE_8_14)
    # 3) 4000 due 2026-07-05 (NOT_DUE)
    factory = get_session_factory()
    async with factory() as db:
        await post_ledger_entry(
            db,
            tenant_id=ctx["tenant_id"],
            customer_id=cid,
            operation_type=LedgerOperationType.DELIVERY_CHARGE,
            amount_signed=Decimal("10000.00"),
            effective_date=date(2026, 5, 10),
            due_date=date(2026, 5, 20),
            reason="Invoice #1",
        )
        await post_ledger_entry(
            db,
            tenant_id=ctx["tenant_id"],
            customer_id=cid,
            operation_type=LedgerOperationType.DELIVERY_CHARGE,
            amount_signed=Decimal("5000.00"),
            effective_date=date(2026, 6, 10),
            due_date=date(2026, 6, 20),
            reason="Invoice #2",
        )
        await post_ledger_entry(
            db,
            tenant_id=ctx["tenant_id"],
            customer_id=cid,
            operation_type=LedgerOperationType.DELIVERY_CHARGE,
            amount_signed=Decimal("4000.00"),
            effective_date=date(2026, 6, 25),
            due_date=date(2026, 7, 5),
            reason="Invoice #3",
        )
        await db.commit()

    # Pay 12000 -> FIFO closes Invoice #1 (10000) completely and 2000 of Invoice #2 (leaving 3000 in OVERDUE_8_14)!
    pay = await api_client.post(
        "/v1/admin/payments",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_id": cust["id"],
            "method": "BANK_TRANSFER",
            "amount": "12000.00",
            "payment_date": "2026-06-29",
            "auto_confirm": True,
        },
    )
    assert pay.status_code == 201

    aging = (await api_client.get("/v1/admin/debts/aging?as_of_date=2026-06-30")).json()
    row = next(r for r in aging if r["customer_id"] == cust["id"])
    assert Decimal(row["balance"]) == Decimal("7000.00")
    assert Decimal(row["overdue_31_plus"]) == Decimal("0.00")
    assert Decimal(row["overdue_8_14"]) == Decimal("3000.00")
    assert Decimal(row["not_due"]) == Decimal("4000.00")
    assert Decimal(row["total_overdue"]) == Decimal("3000.00")
    assert row["max_days_overdue"] == 10
    assert row["whatsapp_reminder_url"].startswith("https://wa.me/77017770001")

    # Test credit policies: BLOCK_ORDER vs REQUIRE_MANAGER_APPROVAL vs WARN_ONLY
    async with factory() as db:
        cs = (
            await db.execute(
                select(CustomerCreditSettings).where(CustomerCreditSettings.customer_id == cid)
            )
        ).scalar_one()
        cs.credit_limit = Decimal("10000.00")
        cs.credit_policy = CreditPolicy.BLOCK_ORDER.value
        await db.commit()

        blocked = await evaluate_credit_control(
            db,
            tenant_id=ctx["tenant_id"],
            customer_id=cid,
            order_total=Decimal("5000.00"),  # projected 12000 > 10000
            as_of_date=date(2026, 6, 30),
        )
        assert blocked.allowed is False

        cs.credit_policy = CreditPolicy.REQUIRE_MANAGER_APPROVAL.value
        await db.commit()
        req_app = await evaluate_credit_control(
            db,
            tenant_id=ctx["tenant_id"],
            customer_id=cid,
            order_total=Decimal("5000.00"),
            as_of_date=date(2026, 6, 30),
        )
        assert req_app.allowed is True
        assert req_app.requires_approval is True

        cs.credit_policy = CreditPolicy.WARN_ONLY.value
        await db.commit()
        warn = await evaluate_credit_control(
            db,
            tenant_id=ctx["tenant_id"],
            customer_id=cid,
            order_total=Decimal("5000.00"),
            as_of_date=date(2026, 6, 30),
        )
        assert warn.allowed is True
        assert warn.requires_approval is False

    # Generate overdue reminder notifications
    rem = await api_client.post(
        "/v1/admin/debts/reminders/generate?as_of_date=2026-06-30",
        headers={"X-CSRF-Token": csrf},
    )
    assert rem.status_code == 200
    assert len(rem.json()) == 1
    assert rem.json()[0]["notification_type"] == "DEBT_REMINDER"
