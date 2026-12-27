from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.production.models import InventoryMovement
from app.domains.tenants.models import Tenant, TenantSettings
from app.main import create_app


async def _setup_tenant() -> dict:
    factory = get_session_factory()
    slug = f"stage7-{uuid.uuid4().hex[:8]}"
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
async def test_returns_price_lock_over_return_guard_double_approve_and_no_prior_restock(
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
                "sku": "RET-S7",
                "name_ru": "Батон",
                "name_kk": "Бөлке",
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
                "shop_name": "Магазин Возврат",
                "contact_person": "Айгуль",
                "phone": "+77013330001",
                "locations": [{"label": "Т1", "address": "ул. Достык 1"}],
            },
        )
    ).json()
    drv = (
        await api_client.post(
            "/v1/admin/drivers",
            headers={"X-CSRF-Token": csrf},
            json={"full_name": "Водитель 1", "phone": "+77013330002"},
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
                "items": [{"product_id": prod["id"], "qty": "20"}],
            },
        )
    ).json()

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
        json={"product_id": prod["id"], "produced_qty": "20", "defect_qty": "0"},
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
    di_id = dlv["items"][0]["id"]

    # Change product base_price from 200 -> 350 AFTER delivery! Return MUST still use 200.00!
    await api_client.patch(
        f"/v1/admin/products/{prod['id']}",
        headers={"X-CSRF-Token": csrf},
        json={"base_price": "350.00"},
    )

    # 1. Over-return (25 > 20 delivered) -> 422 RETURN_EXCEEDS_DELIVERED
    over = await api_client.post(
        "/v1/admin/returns",
        headers={"X-CSRF-Token": csrf},
        json={
            "delivery_id": dlv["id"],
            "return_type": "PRIOR_DELIVERY",
            "reason": "Черствый",
            "items": [{"delivery_item_id": di_id, "returned_qty": "25", "condition": "STALE"}],
        },
    )
    assert over.status_code == 422
    assert over.json()["code"] == "RETURN_EXCEEDS_DELIVERED"

    # 2. Valid return of 5 pcs -> uses historical 200.00 (total_credit = 1000.00, NOT 1750.00)
    ret1 = await api_client.post(
        "/v1/admin/returns",
        headers={"X-CSRF-Token": csrf},
        json={
            "delivery_id": dlv["id"],
            "return_type": "PRIOR_DELIVERY",
            "reason": "Черствый вчерашний",
            "items": [{"delivery_item_id": di_id, "returned_qty": "5", "condition": "STALE"}],
        },
    )
    assert ret1.status_code == 201, ret1.text
    assert Decimal(ret1.json()["total_credit_amount"]) == Decimal("1000.00")

    # 3. Second return of 16 pcs (5 + 16 = 21 > 20) -> 422 RETURN_EXCEEDS_DELIVERED
    over2 = await api_client.post(
        "/v1/admin/returns",
        headers={"X-CSRF-Token": csrf},
        json={
            "delivery_id": dlv["id"],
            "return_type": "PRIOR_DELIVERY",
            "reason": "Еще возврат",
            "items": [{"delivery_item_id": di_id, "returned_qty": "16", "condition": "STALE"}],
        },
    )
    assert over2.status_code == 422

    # 4. Approve return -> 200, second approve -> 409
    app1 = await api_client.post(
        f"/v1/admin/returns/{ret1.json()['id']}/approve",
        headers={"X-CSRF-Token": csrf},
    )
    assert app1.status_code == 200
    assert app1.json()["status"] == "APPROVED"

    app2 = await api_client.post(
        f"/v1/admin/returns/{ret1.json()['id']}/approve",
        headers={"X-CSRF-Token": csrf},
    )
    assert app2.status_code == 409

    # 5. STRICT PROOF: PRIOR_DELIVERY return NEVER created any positive restock movement!
    factory = get_session_factory()
    async with factory() as db:
        mvs = (
            await db.execute(
                select(InventoryMovement).where(InventoryMovement.tenant_id == ctx["tenant_id"])
            )
        ).scalars().all()
        assert all(m.movement_type != "RETURN_RESTOCK_CURRENT" for m in mvs)
        assert len(mvs) == 2  # only PRODUCTION_OUTPUT (+20) and DISPATCH_OUT (-20)
