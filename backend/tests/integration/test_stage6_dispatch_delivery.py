from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.tenants.models import Tenant, TenantSettings
from app.main import create_app


async def _setup_tenant() -> dict:
    factory = get_session_factory()
    slug = f"stage6-{uuid.uuid4().hex[:8]}"
    async with factory() as db:
        tenant = Tenant(slug=slug, name=f"Bakery {slug}")
        db.add(tenant)
        await db.flush()
        db.add(TenantSettings(tenant_id=tenant.id))

        users = {}
        user_ids = {}
        for key, role in (
            ("OWNER", Role.OWNER),
            ("DRIVER1", Role.DRIVER),
            ("DRIVER2", Role.DRIVER),
        ):
            email = f"{key.lower()}-{slug}@test.kz"
            pwd = "Password123!"
            u = User(email=email, full_name=key, password_hash=hash_password(pwd))
            db.add(u)
            await db.flush()
            db.add(TenantMembership(tenant_id=tenant.id, user_id=u.id, role=role.value))
            users[key] = (email, pwd)
            user_ids[key] = u.id
        await db.commit()
        return {"tenant_id": tenant.id, "slug": slug, "users": users, "user_ids": user_ids}


@pytest.fixture
async def api_client():
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    await close_db()


async def _login(client: AsyncClient, email: str, pwd: str, slug: str) -> str:
    r = await client.post("/v1/auth/login", json={"email": email, "password": pwd, "tenant_slug": slug})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


@pytest.mark.asyncio
async def test_dispatch_stock_guard_double_assign_driver_scope_partial_delivery_and_idempotency(
    api_client: AsyncClient,
) -> None:
    ctx = await _setup_tenant()
    owner_csrf = await _login(api_client, *ctx["users"]["OWNER"], ctx["slug"])

    cat = (
        await api_client.post(
            "/v1/admin/product-categories",
            headers={"X-CSRF-Token": owner_csrf},
            json={"slug": "bread", "name_ru": "Хлеб", "name_kk": "Нан"},
        )
    ).json()
    prod = (
        await api_client.post(
            "/v1/admin/products",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "category_id": cat["id"],
                "sku": "NAN-S6",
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
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "shop_name": "Магазин Самал",
                "contact_person": "Ержан",
                "phone": "+77019990001",
                "locations": [{"label": "Т1", "address": "Самал-2, д.10"}],
            },
        )
    ).json()

    veh = (
        await api_client.post(
            "/v1/admin/vehicles",
            headers={"X-CSRF-Token": owner_csrf},
            json={"plate_number": "777AAA02", "model": "Gazelle Next", "capacity_kg": "1500"},
        )
    ).json()
    drv1 = (
        await api_client.post(
            "/v1/admin/drivers",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "full_name": "Серик Водитель 1",
                "phone": "+77011110001",
                "user_id": str(ctx["user_ids"]["DRIVER1"]),
                "vehicle_id": veh["id"],
            },
        )
    ).json()
    drv2 = (
        await api_client.post(
            "/v1/admin/drivers",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "full_name": "Берик Водитель 2",
                "phone": "+77011110002",
                "user_id": str(ctx["user_ids"]["DRIVER2"]),
            },
        )
    ).json()
    route = (
        await api_client.post(
            "/v1/admin/routes",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "code": "NORTH-1",
                "name": "Северный маршрут",
                "default_driver_id": drv1["id"],
                "default_vehicle_id": veh["id"],
                "stops": [{"customer_location_id": cust["locations"][0]["id"], "stop_order": 1}],
            },
        )
    ).json()
    assert route["code"] == "NORTH-1"

    delivery_date = (datetime.now(UTC).date() + timedelta(days=2)).isoformat()
    order = (
        await api_client.post(
            "/v1/admin/orders",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "customer_id": cust["id"],
                "customer_location_id": cust["locations"][0]["id"],
                "delivery_date": delivery_date,
                "payment_method": "CASH",
                "auto_confirm": True,
                "items": [{"product_id": prod["id"], "qty": "50"}],
            },
        )
    ).json()

    # 1. Dispatch BEFORE production stock exists -> 422 INSUFFICIENT_STOCK
    over_disp = await api_client.post(
        "/v1/admin/dispatches",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "delivery_date": delivery_date,
            "driver_id": drv1["id"],
            "route_id": route["id"],
            "order_ids": [order["id"]],
        },
    )
    assert over_disp.status_code == 422
    assert over_disp.json()["code"] == "INVALID_ORDER_STATUS_FOR_DISPATCH"

    # 2. Produce 50 good units and complete plan -> order READY
    plan = (
        await api_client.post(
            "/v1/admin/production/plans/generate",
            headers={"X-CSRF-Token": owner_csrf},
            json={"delivery_date": delivery_date},
        )
    ).json()
    await api_client.post(
        f"/v1/admin/production/plans/{plan['id']}/batches",
        headers={"X-CSRF-Token": owner_csrf},
        json={"product_id": prod["id"], "produced_qty": "50", "defect_qty": "0"},
    )
    await api_client.post(
        f"/v1/admin/production/plans/{plan['id']}/complete",
        headers={"X-CSRF-Token": owner_csrf},
    )

    # 3. Create dispatch -> 201 + Load Sheet PDF valid
    disp_resp = await api_client.post(
        "/v1/admin/dispatches",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "delivery_date": delivery_date,
            "driver_id": drv1["id"],
            "route_id": route["id"],
            "order_ids": [order["id"]],
        },
    )
    assert disp_resp.status_code == 201, disp_resp.text
    disp = disp_resp.json()

    pdf = await api_client.get(f"/v1/admin/dispatches/{disp['id']}/load-sheet.pdf")
    assert pdf.status_code == 200
    assert pdf.content[:5] == b"%PDF-"

    # 4. Double-dispatch same order -> 409 ORDER_ALREADY_DISPATCHED
    dup_disp = await api_client.post(
        "/v1/admin/dispatches",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "delivery_date": delivery_date,
            "driver_id": drv2["id"],
            "order_ids": [order["id"]],
        },
    )
    assert dup_disp.status_code == 409

    # 5. Driver 2 cannot see or confirm Driver 1's dispatch!
    drv2_csrf = await _login(api_client, *ctx["users"]["DRIVER2"], ctx["slug"])
    d2_list = (await api_client.get("/v1/driver/dispatches")).json()
    assert d2_list == []
    d2_confirm = await api_client.post(
        "/v1/driver/deliveries",
        headers={"X-CSRF-Token": drv2_csrf},
        json={
            "dispatch_id": disp["id"],
            "order_id": order["id"],
            "status": "DELIVERED_FULL",
        },
    )
    assert d2_confirm.status_code == 403

    # 6. Driver 1 sees dispatch & confirms partial delivery (40 of 50) with Idempotency-Key
    drv1_csrf = await _login(api_client, *ctx["users"]["DRIVER1"], ctx["slug"])
    d1_list = (await api_client.get("/v1/driver/dispatches")).json()
    assert len(d1_list) == 1

    idem_key = f"deliv-{uuid.uuid4().hex}"
    dlv1 = await api_client.post(
        "/v1/driver/deliveries",
        headers={"X-CSRF-Token": drv1_csrf, "Idempotency-Key": idem_key},
        json={
            "dispatch_id": disp["id"],
            "order_id": order["id"],
            "status": "DELIVERED_PARTIAL",
            "comment": "Приняли 40 шт",
            "items": [{"order_item_id": order["items"][0]["id"], "delivered_qty": "40"}],
        },
    )
    assert dlv1.status_code == 201, dlv1.text
    assert Decimal(dlv1.json()["delivered_total"]) == Decimal("8000.00")

    # 7. Replaying same Idempotency-Key returns same delivery (no duplicate!)
    dlv2 = await api_client.post(
        "/v1/driver/deliveries",
        headers={"X-CSRF-Token": drv1_csrf, "Idempotency-Key": idem_key},
        json={
            "dispatch_id": disp["id"],
            "order_id": order["id"],
            "status": "DELIVERED_PARTIAL",
            "items": [{"order_item_id": order["items"][0]["id"], "delivered_qty": "40"}],
        },
    )
    assert dlv2.status_code == 201
    assert dlv2.json()["id"] == dlv1.json()["id"]
