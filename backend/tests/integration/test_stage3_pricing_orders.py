from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.orders.models import OrderRevision
from app.domains.tenants.models import Tenant, TenantSettings
from app.main import create_app


async def _setup_tenant(prefix: str) -> dict:
    factory = get_session_factory()
    slug = f"{prefix}-{uuid.uuid4().hex[:8]}"
    async with factory() as db:
        tenant = Tenant(slug=slug, name=f"Bakery {slug}")
        db.add(tenant)
        await db.flush()
        db.add(TenantSettings(tenant_id=tenant.id))

        email = f"owner-{slug}@test.kz"
        password = "Password123!"
        user = User(email=email, full_name="Owner", password_hash=hash_password(password))
        db.add(user)
        await db.flush()
        db.add(TenantMembership(tenant_id=tenant.id, user_id=user.id, role=Role.OWNER.value))
        await db.commit()
        return {"tenant_id": tenant.id, "tenant_slug": slug, "email": email, "password": password}


@pytest.fixture
async def api_client():
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    await close_db()


async def _login(client: AsyncClient, ctx: dict) -> str:
    resp = await client.post(
        "/v1/auth/login",
        json={
            "email": ctx["email"],
            "password": ctx["password"],
            "tenant_slug": ctx["tenant_slug"],
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["csrf_token"]


@pytest.mark.asyncio
async def test_pricing_precedence_stale_quote_idempotency_repeat_and_edit(
    api_client: AsyncClient,
) -> None:
    ctx = await _setup_tenant("stage3")
    staff_csrf = await _login(api_client, ctx)

    # 1. Create category & 3 products (PIECE with step 10, PIECE with step 1, KG with precision 2)
    cat = (
        await api_client.post(
            "/v1/admin/product-categories",
            headers={"X-CSRF-Token": staff_csrf},
            json={"slug": "bread", "name_ru": "Хлеб", "name_kk": "Нан"},
        )
    ).json()

    p1 = (
        await api_client.post(
            "/v1/admin/products",
            headers={"X-CSRF-Token": staff_csrf},
            json={
                "category_id": cat["id"],
                "sku": "LEP-1",
                "name_ru": "Лепёшка классическая",
                "name_kk": "Классикалық нан",
                "unit": "PIECE",
                "qty_precision": 0,
                "base_price": "250.00",
                "min_order_qty": "10",
                "qty_step": "10",
            },
        )
    ).json()

    p2 = (
        await api_client.post(
            "/v1/admin/products",
            headers={"X-CSRF-Token": staff_csrf},
            json={
                "category_id": cat["id"],
                "sku": "SAM-1",
                "name_ru": "Самса с говядиной",
                "name_kk": "Сиыр еті самсасы",
                "unit": "PIECE",
                "qty_precision": 0,
                "base_price": "350.00",
                "min_order_qty": "10",
                "qty_step": "5",
            },
        )
    ).json()

    p3 = (
        await api_client.post(
            "/v1/admin/products",
            headers={"X-CSRF-Token": staff_csrf},
            json={
                "category_id": cat["id"],
                "sku": "BAU-KG",
                "name_ru": "Баурсаки весовые",
                "name_kk": "Бауырсақтар",
                "unit": "KG",
                "qty_precision": 2,
                "base_price": "1500.00",
                "min_order_qty": "1",
                "qty_step": "0.5",
            },
        )
    ).json()

    # 2. Create customer group, price list, customer, and individual customer price
    grp = (
        await api_client.post(
            "/v1/admin/customer-groups",
            headers={"X-CSRF-Token": staff_csrf},
            json={"code": "retail", "name_ru": "Розница", "name_kk": "Бөлшек"},
        )
    ).json()

    pl = (
        await api_client.post(
            "/v1/admin/pricing/price-lists",
            headers={"X-CSRF-Token": staff_csrf},
            json={
                "code": "opt-std",
                "name": "Оптовый стандарт",
                "delivery_fee": "1500.00",
                "free_delivery_threshold": "15000.00",
                "volume_discount_tiers": [{"min_total": "20000.00", "percent": "5.00"}],
                "fixed_discount_amount": "500.00",
                "discount_priority": "BEST_SINGLE",
                "items": [
                    {"product_id": p1["id"], "unit_price": "230.00"},
                    {"product_id": p2["id"], "unit_price": "320.00"},
                ],
            },
        )
    )
    assert pl.status_code == 201, pl.text
    pl_id = pl.json()["id"]

    # Assign price list to group
    asg = await api_client.put(
        f"/v1/admin/pricing/customer-groups/{grp['id']}/price-list",
        headers={"X-CSRF-Token": staff_csrf},
        json={"price_list_id": pl_id},
    )
    assert asg.status_code == 200

    cust = (
        await api_client.post(
            "/v1/admin/customers",
            headers={"X-CSRF-Token": staff_csrf},
            json={
                "customer_group_id": grp["id"],
                "shop_name": "Магазин Алтын",
                "contact_person": "Ербол",
                "phone": "+77019991122",
                "allowed_payment_methods": ["CASH", "QR"],
                "locations": [{"label": "Центр", "address": "ул. Достык 10"}],
            },
        )
    ).json()
    cust_id = cust["id"]
    loc_id = cust["locations"][0]["id"]

    # Priority 1 individual price on p1 = 210.00 (beats group 230.00 and base 250.00)
    cp = await api_client.put(
        "/v1/admin/pricing/customer-prices",
        headers={"X-CSRF-Token": staff_csrf},
        json={"customer_id": cust_id, "product_id": p1["id"], "unit_price": "210.00"},
    )
    assert cp.status_code == 200

    # Issue personal link & open customer session
    link = (
        await api_client.post(
            f"/v1/admin/customers/{cust_id}/access-link",
            headers={"X-CSRF-Token": staff_csrf},
            json={},
        )
    ).json()

    exch = await api_client.post("/v1/customer/session", json={"token": link["raw_token"]})
    assert exch.status_code == 200
    cust_csrf = exch.json()["csrf_token"]

    # 3. Verify customer catalog precedence: p1 -> 210 (CUSTOMER_PRICE), p2 -> 320 (GROUP_PRICE_LIST), p3 -> 1500 (BASE_PRICE)
    cat_resp = await api_client.get("/v1/customer/catalog")
    assert cat_resp.status_code == 200, cat_resp.text
    catalog = cat_resp.json()
    by_id = {p["id"]: p for p in catalog["products"]}
    assert by_id[p1["id"]]["unit_price"] == "210.00"
    assert by_id[p1["id"]]["price_source"] == "CUSTOMER_PRICE"
    assert by_id[p2["id"]]["unit_price"] == "320.00"
    assert by_id[p2["id"]]["price_source"] == "GROUP_PRICE_LIST"
    assert by_id[p3["id"]]["unit_price"] == "1500.00"
    assert by_id[p3["id"]]["price_source"] == "BASE_PRICE"

    delivery_date = catalog["available_delivery_dates"][1]  # safely after earliest

    # 4. Create server quote: 50*210 (10500) + 20*320 (6400) + 2.5*1500 (3750) = 20,650.00
    # Free delivery (>= 15,000) -> delivery_fee = 0.00
    # BEST_SINGLE: 5% of 20,650 = 1,032.50 vs fixed 500.00 -> discount = 1,032.50
    # Total = 20,650.00 - 1,032.50 = 19,617.50
    quote_resp = await api_client.post(
        "/v1/customer/quotes",
        headers={"X-CSRF-Token": cust_csrf},
        json={
            "items": [
                {"product_id": p1["id"], "qty": "50"},
                {"product_id": p2["id"], "qty": "20"},
                {"product_id": p3["id"], "qty": "2.5"},
            ]
        },
    )
    assert quote_resp.status_code == 200, quote_resp.text
    quote = quote_resp.json()
    assert quote["subtotal_amount"] == "20650.00"
    assert quote["discount_amount"] == "1032.50"
    assert quote["delivery_fee"] == "0.00"
    assert quote["total_amount"] == "19617.50"

    # 5. Admin changes p1 price to 220.00 -> submitting stale quote MUST fail with 409 STALE_PRICE_QUOTE
    await api_client.put(
        "/v1/admin/pricing/customer-prices",
        headers={"X-CSRF-Token": staff_csrf},
        json={"customer_id": cust_id, "product_id": p1["id"], "unit_price": "220.00"},
    )
    stale_order = await api_client.post(
        "/v1/customer/orders",
        headers={"X-CSRF-Token": cust_csrf, "Idempotency-Key": "order-idem-stale-1"},
        json={
            "customer_location_id": loc_id,
            "delivery_date": delivery_date,
            "payment_method": "CASH",
            "quote_id": quote["id"],
            "items": [
                {"product_id": p1["id"], "qty": "50"},
                {"product_id": p2["id"], "qty": "20"},
                {"product_id": p3["id"], "qty": "2.5"},
            ],
        },
    )
    assert stale_order.status_code == 409
    assert stale_order.json()["code"] == "STALE_PRICE_QUOTE"

    # 6. Fresh quote & idempotent double-submit
    fresh_quote = (
        await api_client.post(
            "/v1/customer/quotes",
            headers={"X-CSRF-Token": cust_csrf},
            json={
                "items": [
                    {"product_id": p1["id"], "qty": "50"},
                    {"product_id": p2["id"], "qty": "20"},
                    {"product_id": p3["id"], "qty": "2.5"},
                ]
            },
        )
    ).json()

    order_payload = {
        "customer_location_id": loc_id,
        "delivery_date": delivery_date,
        "payment_method": "CASH",
        "quote_id": fresh_quote["id"],
        "comment": "Утром к 07:00",
        "items": [
            {"product_id": p1["id"], "qty": "50"},
            {"product_id": p2["id"], "qty": "20"},
            {"product_id": p3["id"], "qty": "2.5"},
        ],
    }
    created1 = await api_client.post(
        "/v1/customer/orders",
        headers={"X-CSRF-Token": cust_csrf, "Idempotency-Key": "order-idem-ok-1"},
        json=order_payload,
    )
    assert created1.status_code == 201, created1.text
    order_data = created1.json()
    assert order_data["total_amount"] == fresh_quote["total_amount"]

    # Double submit with SAME idempotency key returns same order ID
    created2 = await api_client.post(
        "/v1/customer/orders",
        headers={"X-CSRF-Token": cust_csrf, "Idempotency-Key": "order-idem-ok-1"},
        json=order_payload,
    )
    assert created2.status_code == 201
    assert created2.json()["id"] == order_data["id"]

    # Same idempotency key with DIFFERENT payload -> 409 IDEMPOTENCY_CONFLICT
    conflict_idem = await api_client.post(
        "/v1/customer/orders",
        headers={"X-CSRF-Token": cust_csrf, "Idempotency-Key": "order-idem-ok-1"},
        json={**order_payload, "comment": "Changed comment"},
    )
    assert conflict_idem.status_code == 409
    assert conflict_idem.json()["code"] == "IDEMPOTENCY_CONFLICT"

    # 7. Validation guards: wrong payment method & invalid qty_step
    bad_pay = await api_client.post(
        "/v1/customer/orders",
        headers={"X-CSRF-Token": cust_csrf},
        json={**order_payload, "quote_id": None, "payment_method": "INVOICE"},
    )
    assert bad_pay.status_code == 422
    assert bad_pay.json()["code"] == "PAYMENT_METHOD_NOT_ALLOWED"

    bad_step = await api_client.post(
        "/v1/customer/orders",
        headers={"X-CSRF-Token": cust_csrf},
        json={
            **order_payload,
            "quote_id": None,
            "items": [{"product_id": p1["id"], "qty": "15"}],  # step is 10
        },
    )
    assert bad_step.status_code == 422
    assert bad_step.json()["code"] == "INVALID_QTY_STEP"

    # 8. Historical snapshot immutability + previous-order price change detection
    await api_client.put(
        "/v1/admin/pricing/customer-prices",
        headers={"X-CSRF-Token": staff_csrf},
        json={"customer_id": cust_id, "product_id": p1["id"], "unit_price": "225.00"},
    )
    orders_list = (await api_client.get("/v1/customer/orders")).json()
    assert len(orders_list) == 1
    assert orders_list[0]["total_amount"] == order_data["total_amount"]  # unchanged!

    prev = (await api_client.get("/v1/customer/previous-order")).json()
    assert prev["found"] is True
    assert prev["price_changed_count"] == 1

    # 9. Customer pre-cutoff edit increments revision_number & logs OrderRevision
    edited = await api_client.patch(
        f"/v1/customer/orders/{order_data['id']}",
        headers={"X-CSRF-Token": cust_csrf},
        json={
            "comment": "Обновлённый комментарий",
            "items": [
                {"product_id": p1["id"], "qty": "60"},
                {"product_id": p2["id"], "qty": "20"},
            ],
        },
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["revision_number"] == 2
    assert edited.json()["comment"] == "Обновлённый комментарий"

    factory = get_session_factory()
    async with factory() as db:
        revs = (
            await db.execute(
                select(OrderRevision).where(OrderRevision.order_id == uuid.UUID(order_data["id"]))
            )
        ).scalars().all()
        assert len(revs) == 2

    # 10. Reject past delivery_date (cutoff guard)
    yesterday = (
        __import__("datetime").date.fromisoformat(catalog["earliest_delivery_date"])
        - timedelta(days=1)
    ).isoformat()
    past_order = await api_client.post(
        "/v1/customer/orders",
        headers={"X-CSRF-Token": cust_csrf},
        json={**order_payload, "quote_id": None, "delivery_date": yesterday},
    )
    assert past_order.status_code == 422
    assert past_order.json()["code"] == "ORDER_CUTOFF_PASSED"
