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
from app.domains.orders.models import OrderItem
from app.domains.production.models import InventoryMovement, ProductionPlanOrderLink
from app.domains.tenants.models import Tenant, TenantSettings
from app.main import create_app


async def _setup_tenant() -> dict:
    factory = get_session_factory()
    slug = f"stage5-{uuid.uuid4().hex[:8]}"
    async with factory() as db:
        tenant = Tenant(slug=slug, name=f"Bakery {slug}")
        db.add(tenant)
        await db.flush()
        db.add(TenantSettings(tenant_id=tenant.id))
        users = {}
        for role in (Role.OWNER, Role.BAKER):
            email = f"{role.value.lower()}-{slug}@test.kz"
            pwd = "Password123!"
            u = User(email=email, full_name=role.value, password_hash=hash_password(pwd))
            db.add(u)
            await db.flush()
            db.add(TenantMembership(tenant_id=tenant.id, user_id=u.id, role=role.value))
            users[role.value] = (email, pwd)
        await db.commit()
        return {"tenant_id": tenant.id, "slug": slug, "users": users}


@pytest.fixture
async def api_client():
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    await close_db()


async def _login(client: AsyncClient, email: str, pwd: str, slug: str) -> str:
    r = await client.post("/v1/auth/login", json={"email": email, "password": pwd, "tenant_slug": slug})
    assert r.status_code == 200
    return r.json()["csrf_token"]


@pytest.mark.asyncio
async def test_production_plan_aggregation_revisions_batches_shortage_and_pdf(
    api_client: AsyncClient,
) -> None:
    ctx = await _setup_tenant()
    owner_csrf = await _login(api_client, *ctx["users"]["OWNER"], ctx["slug"])

    # Create category + product with 10% reserve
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
                "sku": "TND-S5",
                "name_ru": "Тандырная лепешка",
                "name_kk": "Тандыр нан",
                "unit": "PIECE",
                "qty_precision": 0,
                "base_price": "180.00",
                "min_order_qty": "10",
                "qty_step": "10",
                "default_reserve_type": "PERCENT",
                "default_reserve_value": "10",
            },
        )
    ).json()

    c1 = (
        await api_client.post(
            "/v1/admin/customers",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "shop_name": "Магазин 1",
                "contact_person": "Асан",
                "phone": "+77015550001",
                "locations": [{"label": "Т1", "address": "Абая 1"}],
            },
        )
    ).json()
    c2 = (
        await api_client.post(
            "/v1/admin/customers",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "shop_name": "Магазин 2",
                "contact_person": "Усен",
                "phone": "+77015550002",
                "locations": [{"label": "Т2", "address": "Абая 2"}],
            },
        )
    ).json()

    delivery_date = (datetime.now(UTC).date() + timedelta(days=2)).isoformat()

    # Order 1: 60 pcs, Order 2: 40 pcs -> total 100 pcs + 10% reserve = 110 planned
    o1 = (
        await api_client.post(
            "/v1/admin/orders",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "customer_id": c1["id"],
                "customer_location_id": c1["locations"][0]["id"],
                "delivery_date": delivery_date,
                "payment_method": "CASH",
                "auto_confirm": True,
                "items": [{"product_id": prod["id"], "qty": "60"}],
            },
        )
    ).json()
    o2 = (
        await api_client.post(
            "/v1/admin/orders",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "customer_id": c2["id"],
                "customer_location_id": c2["locations"][0]["id"],
                "delivery_date": delivery_date,
                "payment_method": "CASH",
                "auto_confirm": True,
                "items": [{"product_id": prod["id"], "qty": "40"}],
            },
        )
    ).json()

    # Generate Plan Rev 1
    p1_resp = await api_client.post(
        "/v1/admin/production/plans/generate",
        headers={"X-CSRF-Token": owner_csrf},
        json={"delivery_date": delivery_date},
    )
    assert p1_resp.status_code == 201, p1_resp.text
    p1 = p1_resp.json()
    assert p1["revision_number"] == 1
    assert p1["linked_order_count"] == 2
    assert Decimal(p1["items"][0]["ordered_qty"]) == Decimal("100")
    assert Decimal(p1["items"][0]["reserve_qty"]) == Decimal("10")
    assert Decimal(p1["items"][0]["planned_qty"]) == Decimal("110")

    # Baker enters a batch: 90 produced, 10 defect -> good_qty = 80 (shortage of 20 vs 100 ordered)
    baker_csrf = await _login(api_client, *ctx["users"]["BAKER"], ctx["slug"])
    batch_resp = await api_client.post(
        f"/v1/admin/production/plans/{p1['id']}/batches",
        headers={"X-CSRF-Token": baker_csrf},
        json={
            "product_id": prod["id"],
            "produced_qty": "90",
            "defect_qty": "10",
            "defect_reason": "Подгорела первая партия",
        },
    )
    assert batch_resp.status_code == 201, batch_resp.text
    p1_after = batch_resp.json()
    assert Decimal(p1_after["items"][0]["good_qty"]) == Decimal("80")
    assert Decimal(p1_after["items"][0]["shortage_qty"]) == Decimal("20")

    # Verify inventory movement +80 was created
    factory = get_session_factory()
    async with factory() as db:
        mvs = (
            await db.execute(
                select(InventoryMovement).where(InventoryMovement.tenant_id == ctx["tenant_id"])
            )
        ).scalars().all()
        assert len(mvs) == 1
        assert mvs[0].qty_delta == Decimal("80")
        assert mvs[0].movement_type == "PRODUCTION_OUTPUT"

        # Verify active order links count = 2 (no duplication)
        active_links = (
            await db.execute(
                select(ProductionPlanOrderLink).where(
                    ProductionPlanOrderLink.tenant_id == ctx["tenant_id"],
                    ProductionPlanOrderLink.is_active.is_(True),
                )
            )
        ).scalars().all()
        assert len(active_links) == 2

    # Owner allocates shortage explicitly: 50 to o1, 30 to o2 (sum=80 <= good_qty=80)
    owner_csrf = await _login(api_client, *ctx["users"]["OWNER"], ctx["slug"])
    # Exceeding good_qty (60+30=90 > 80) must be rejected 422
    bad_alloc = await api_client.post(
        f"/v1/admin/production/plans/{p1['id']}/allocate-shortage",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "product_id": prod["id"],
            "reason": "Превышение",
            "allocations": [
                {"order_id": o1["id"], "order_item_id": o1["items"][0]["id"], "allocated_qty": "60"},
                {"order_id": o2["id"], "order_item_id": o2["items"][0]["id"], "allocated_qty": "30"},
            ],
        },
    )
    assert bad_alloc.status_code == 422

    ok_alloc = await api_client.post(
        f"/v1/admin/production/plans/{p1['id']}/allocate-shortage",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "product_id": prod["id"],
            "reason": "Пропорциональное распределение дефицита",
            "allocations": [
                {"order_id": o1["id"], "order_item_id": o1["items"][0]["id"], "allocated_qty": "50"},
                {"order_id": o2["id"], "order_item_id": o2["items"][0]["id"], "allocated_qty": "30"},
            ],
        },
    )
    assert ok_alloc.status_code == 200

    async with factory() as db:
        oi1 = (
            await db.execute(select(OrderItem).where(OrderItem.id == uuid.UUID(o1["items"][0]["id"])))
        ).scalar_one()
        assert oi1.allocated_qty == Decimal("50")

    # Regenerate plan after post-order addition -> Revision 2 with visible diff, old links deactivated
    o3 = (
        await api_client.post(
            "/v1/admin/orders",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "customer_id": c1["id"],
                "customer_location_id": c1["locations"][0]["id"],
                "delivery_date": delivery_date,
                "payment_method": "CASH",
                "auto_confirm": True,
                "items": [{"product_id": prod["id"], "qty": "20"}],
            },
        )
    ).json()
    assert o3["status"] == "CONFIRMED"

    p2_resp = await api_client.post(
        "/v1/admin/production/plans/generate",
        headers={"X-CSRF-Token": owner_csrf},
        json={"delivery_date": delivery_date},
    )
    assert p2_resp.status_code == 201
    p2 = p2_resp.json()
    assert p2["revision_number"] == 2
    assert p2["diff_summary_json"]["changes"][0]["delta"] == "20.000"
    assert Decimal(p2["items"][0]["ordered_qty"]) == Decimal("120")

    # Complete plan -> orders transition to READY + verify PDF sheet
    comp = await api_client.post(
        f"/v1/admin/production/plans/{p2['id']}/complete",
        headers={"X-CSRF-Token": owner_csrf},
    )
    assert comp.status_code == 200
    assert comp.json()["status"] == "COMPLETED"

    pdf_resp = await api_client.get(f"/v1/admin/production/plans/{p2['id']}/sheet.pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content[:5] == b"%PDF-"
