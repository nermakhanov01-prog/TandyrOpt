"""Stage 12: All 14 Mandatory Negative & Adversarial Verification Scenarios."""
from __future__ import annotations

import uuid
from datetime import date, time, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.core.database import close_db, get_session_factory
from app.core.errors import AppError
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.customers.models import (
    CreditPolicy,
    Customer,
    CustomerCreditSettings,
    CustomerLocation,
)
from app.domains.customers.service import issue_customer_access_link, revoke_customer_access_links
from app.domains.dispatch.models import (
    Delivery,
    DeliveryItem,
    Dispatch,
    DispatchItem,
    Driver,
    Route,
    Vehicle,
)
from app.domains.finance.models import LedgerOperationType
from app.domains.finance.service import post_ledger_entry, reverse_ledger_entry
from app.domains.orders.models import Order, OrderItem, OrderStatus
from app.domains.orders.state_machine import validate_transition
from app.domains.pricing.models import PriceSource
from app.domains.production.models import InventoryMovement, InventoryMovementType
from app.domains.products.models import Product, ProductCategory, ProductUnit
from app.domains.returns.models import ReturnCondition, ReturnType
from app.domains.returns.schemas import ReturnCreateRequest, ReturnItemCreate
from app.domains.returns.service import approve_return, create_return
from app.domains.tenants.models import Tenant, TenantSettings
from app.main import app


@pytest.fixture(autouse=True)
async def _reset_db_pool():
    yield
    await close_db()


async def _add_member(db, tenant_id, email: str, full_name: str, password: str, role: Role) -> User:
    u = User(email=email, full_name=full_name, password_hash=hash_password(password), is_active=True)
    db.add(u)
    await db.flush()
    db.add(TenantMembership(tenant_id=tenant_id, user_id=u.id, role=role.value))
    return u


async def _make_tenant(db, slug_prefix: str) -> tuple[Tenant, User, Customer, CustomerLocation, Product]:
    slug = f"{slug_prefix}-{uuid.uuid4().hex[:6]}"
    tenant = Tenant(name=f"Bakery {slug}", slug=slug, default_currency="KZT", is_active=True)
    db.add(tenant)
    await db.flush()
    db.add(
        TenantSettings(
            tenant_id=tenant.id,
            order_cutoff_time=time(23, 59),
            allow_operator_post_cutoff_edit=False,
        )
    )
    owner = await _add_member(db, tenant.id, f"owner@{slug}.kz", "Owner", "OwnerPass123!", Role.OWNER)
    cat = ProductCategory(tenant_id=tenant.id, slug="bread", name_ru="Хлеб", name_kk="Нан")
    db.add(cat)
    await db.flush()
    prod = Product(
        tenant_id=tenant.id,
        category_id=cat.id,
        sku=f"SKU-{uuid.uuid4().hex[:6]}",
        name_ru="Тандыр нан",
        name_kk="Тандыр нан",
        unit=ProductUnit.PIECE.value,
        base_price=Decimal("200.00"),
        cost_price=Decimal("100.00"),
        min_order_qty=Decimal("1"),
        qty_step=Decimal("1"),
        is_active=True,
    )
    db.add(prod)
    cust = Customer(
        tenant_id=tenant.id,
        shop_name=f"Shop {slug}",
        contact_person="Buyer",
        phone="+77010000001",
        phone_normalized="+77010000001",
        is_active=True,
    )
    db.add(cust)
    await db.flush()
    loc = CustomerLocation(
        tenant_id=tenant.id,
        customer_id=cust.id,
        label="Main",
        address="Abay 1",
        is_primary=True,
        is_active=True,
    )
    db.add(loc)
    await db.commit()
    return tenant, owner, cust, loc, prod


async def _make_order_with_item(
    db, *, tenant_id, customer_id, location_id, product: Product, qty: Decimal, status: OrderStatus, delivery_date: date
) -> tuple[Order, OrderItem]:
    total = (qty * Decimal("200.00")).quantize(Decimal("0.01"))
    order = Order(
        tenant_id=tenant_id,
        customer_id=customer_id,
        customer_location_id=location_id,
        order_number=f"ORD-{uuid.uuid4().hex[:6]}",
        status=status.value,
        payment_method="CASH",
        order_business_date=delivery_date,
        production_date=delivery_date,
        delivery_date=delivery_date,
        pricing_version="v1-test",
        subtotal_amount=total,
        discount_amount=Decimal("0.00"),
        delivery_fee=Decimal("0.00"),
        total_amount=total,
        currency="KZT",
    )
    db.add(order)
    await db.flush()
    oi = OrderItem(
        tenant_id=tenant_id,
        order_id=order.id,
        product_id=product.id,
        product_sku_snapshot=product.sku,
        product_name_ru_snapshot=product.name_ru,
        product_name_kk_snapshot=product.name_kk,
        unit_snapshot=product.unit,
        ordered_qty=qty,
        unit_price=Decimal("200.00"),
        discount_amount=Decimal("0.00"),
        line_total=total,
        price_source=PriceSource.BASE_PRICE.value,
    )
    db.add(oi)
    await db.flush()
    return order, oi


async def _login_staff(client: AsyncClient, slug: str, email: str, password: str) -> str:
    r = await client.post(
        "/v1/auth/login",
        json={"tenant_slug": slug, "email": email, "password": password},
    )
    assert r.status_code == 200, r.text
    csrf = client.cookies.get("tandyr_staff_csrf")
    assert csrf
    return csrf


@pytest.mark.asyncio
async def test_neg_01_cross_tenant_api_isolation():
    """Scenario 1: Tenant B cannot access Tenant A customers via API."""
    async with get_session_factory()() as db:
        t1, o1, c1, _, _ = await _make_tenant(db, "neg1a")
        t2, o2, _, _, _ = await _make_tenant(db, "neg1b")
        c1_id, t2_slug, o2_email = c1.id, t2.slug, o2.email

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await _login_staff(client, t2_slug, o2_email, "OwnerPass123!")
        r = await client.get(f"/v1/admin/customers/{c1_id}")
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_neg_02_db_composite_fk_cross_tenant_rejected():
    """Scenario 2: PostgreSQL composite FK rejects inserting Order with mismatched tenant_id."""
    async with get_session_factory()() as db:
        t1, _, c1, l1, _ = await _make_tenant(db, "neg2a")
        t2, _, _, _, _ = await _make_tenant(db, "neg2b")

        bad_order = Order(
            tenant_id=t2.id,
            customer_id=c1.id,  # belongs to t1!
            customer_location_id=l1.id,
            order_number=f"BAD-{uuid.uuid4().hex[:6]}",
            status=OrderStatus.CONFIRMED.value,
            payment_method="CASH",
            order_business_date=date.today(),
            production_date=date.today(),
            delivery_date=date.today(),
            pricing_version="v1",
            subtotal_amount=Decimal("200.00"),
            discount_amount=Decimal("0.00"),
            delivery_fee=Decimal("0.00"),
            total_amount=Decimal("200.00"),
            currency="KZT",
        )
        db.add(bad_order)
        with pytest.raises(IntegrityError):
            await db.flush()
        await db.rollback()


@pytest.mark.asyncio
async def test_neg_03_direct_sql_ledger_update_and_delete_blocked():
    """Scenario 3: PostgreSQL trigger blocks raw SQL UPDATE and DELETE on financial_ledger."""
    async with get_session_factory()() as db:
        t, o, c, _, _ = await _make_tenant(db, "neg3")
        entry = await post_ledger_entry(
            db,
            tenant_id=t.id,
            customer_id=c.id,
            operation_type=LedgerOperationType.DELIVERY_CHARGE,
            amount_signed=Decimal("1000.00"),
            effective_date=date.today(),
            reason="Immutability check",
            created_by_user_id=o.id,
        )
        await db.commit()
        entry_id = entry.id

        with pytest.raises(Exception, match="append-only"):
            await db.execute(
                text("UPDATE financial_ledger SET amount_signed = 1.00 WHERE id = :id"),
                {"id": entry_id},
            )
        await db.rollback()

        with pytest.raises(Exception, match="append-only"):
            await db.execute(
                text("DELETE FROM financial_ledger WHERE id = :id"),
                {"id": entry_id},
            )
        await db.rollback()


@pytest.mark.asyncio
async def test_neg_04_stale_price_quote_rejected_409():
    """Scenario 4: Price change between quote and order submission returns 409 STALE_PRICE_QUOTE."""
    async with get_session_factory()() as db:
        t, o, c, loc, p = await _make_tenant(db, "neg4")
        p_id, loc_id = p.id, loc.id
        link_res = await issue_customer_access_link(
            db, tenant_id=t.id, customer_id=c.id, expires_in_days=30,
            actor_user_id=o.id, actor_role=Role.OWNER.value,
        )
        raw_token = link_res.raw_token

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_tok = await client.post("/v1/customer/session", json={"token": raw_token})
        assert r_tok.status_code == 200
        cust_csrf = client.cookies.get("tandyr_cust_csrf")

        r_q = await client.post(
            "/v1/customer/quotes",
            headers={"X-CSRF-Token": cust_csrf},
            json={"items": [{"product_id": str(p_id), "qty": "5"}]},
        )
        assert r_q.status_code == 200, r_q.text
        quote_id = r_q.json()["id"]

        # Mutate product base_price to invalidate pricing_version
        async with get_session_factory()() as db:
            prod = (await db.execute(select(Product).where(Product.id == p_id))).scalar_one()
            prod.base_price = Decimal("250.00")
            await db.commit()

        r_ord = await client.post(
            "/v1/customer/orders",
            headers={"X-CSRF-Token": cust_csrf, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "quote_id": quote_id,
                "customer_location_id": str(loc_id),
                "delivery_date": (date.today() + timedelta(days=3)).isoformat(),
                "payment_method": "CASH",
                "items": [{"product_id": str(p_id), "qty": "5"}],
            },
        )
        assert r_ord.status_code == 409, r_ord.text
        assert r_ord.json()["code"] == "STALE_PRICE_QUOTE"


@pytest.mark.asyncio
async def test_neg_05_invalid_order_state_transition_rejected():
    """Scenario 5: Illegal order status jump (CONFIRMED -> DELIVERED) raises 409 INVALID_ORDER_TRANSITION."""
    with pytest.raises(AppError) as exc:
        validate_transition(OrderStatus.CONFIRMED, OrderStatus.DELIVERED)
    assert exc.value.status_code == 409
    assert exc.value.code == "INVALID_ORDER_TRANSITION"


@pytest.mark.asyncio
async def test_neg_06_post_cutoff_operator_edit_forbidden_403():
    """Scenario 6: Operator post-cutoff order edit is blocked with 403 when tenant disables it."""
    async with get_session_factory()() as db:
        t, o, c, loc, p = await _make_tenant(db, "neg6")
        ts = (await db.execute(select(TenantSettings).where(TenantSettings.tenant_id == t.id))).scalar_one()
        ts.order_cutoff_time = time(0, 1)
        ts.allow_operator_post_cutoff_edit = False
        op = await _add_member(db, t.id, f"op@{t.slug}.kz", "Op", "OpPass123!", Role.OPERATOR)
        order, _ = await _make_order_with_item(
            db, tenant_id=t.id, customer_id=c.id, location_id=loc.id, product=p,
            qty=Decimal("2"), status=OrderStatus.CONFIRMED, delivery_date=date.today() - timedelta(days=1),
        )
        await db.commit()
        t_slug, op_email, order_id, p_id = t.slug, op.email, order.id, p.id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        csrf = await _login_staff(client, t_slug, op_email, "OpPass123!")
        r = await client.patch(
            f"/v1/admin/orders/{order_id}",
            headers={"X-CSRF-Token": csrf},
            json={
                "items": [{"product_id": str(p_id), "qty": "3"}],
                "reason": "Post cutoff attempt by operator",
            },
        )
        assert r.status_code == 403, r.text


@pytest.mark.asyncio
async def test_neg_07_over_dispatch_without_inventory_rejected_422():
    """Scenario 7: Dispatching more qty than available in inventory_movements returns 422."""
    async with get_session_factory()() as db:
        t, o, c, loc, p = await _make_tenant(db, "neg7")
        drv_user = await _add_member(db, t.id, f"drv@{t.slug}.kz", "Drv", "DrvPass123!", Role.DRIVER)
        drv = Driver(tenant_id=t.id, user_id=drv_user.id, full_name="Driver 1", phone="+7701")
        veh = Vehicle(tenant_id=t.id, plate_number="001AAA02", model="Gazelle")
        rt = Route(tenant_id=t.id, code="R1", name="Center")
        db.add_all([drv, veh, rt])
        order, _ = await _make_order_with_item(
            db, tenant_id=t.id, customer_id=c.id, location_id=loc.id, product=p,
            qty=Decimal("10"), status=OrderStatus.READY, delivery_date=date.today(),
        )
        db.add(
            InventoryMovement(
                tenant_id=t.id, product_id=p.id, delivery_date=date.today(),
                movement_type=InventoryMovementType.PRODUCTION_OUTPUT.value,
                qty_delta=Decimal("3"), reference_type="test",
            )
        )
        await db.commit()
        t_slug, o_email, rt_id, drv_id, veh_id, ord_id = t.slug, o.email, rt.id, drv.id, veh.id, order.id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        csrf = await _login_staff(client, t_slug, o_email, "OwnerPass123!")
        r = await client.post(
            "/v1/admin/dispatches",
            headers={"X-CSRF-Token": csrf},
            json={
                "delivery_date": date.today().isoformat(),
                "route_id": str(rt_id),
                "driver_id": str(drv_id),
                "vehicle_id": str(veh_id),
                "order_ids": [str(ord_id)],
            },
        )
        assert r.status_code == 422, r.text
        assert r.json()["code"] == "INSUFFICIENT_STOCK"


@pytest.mark.asyncio
async def test_neg_08_double_dispatch_rejected_409():
    """Scenario 8: Same order cannot be dispatched twice (anti-double-dispatch guard)."""
    async with get_session_factory()() as db:
        t, o, c, loc, p = await _make_tenant(db, "neg8")
        drv_user = await _add_member(db, t.id, f"drv@{t.slug}.kz", "Drv", "DrvPass123!", Role.DRIVER)
        drv = Driver(tenant_id=t.id, user_id=drv_user.id, full_name="Driver 1", phone="+7701")
        veh = Vehicle(tenant_id=t.id, plate_number="002AAA02", model="Gazelle")
        rt = Route(tenant_id=t.id, code="R1", name="Center")
        db.add_all([drv, veh, rt])
        order, _ = await _make_order_with_item(
            db, tenant_id=t.id, customer_id=c.id, location_id=loc.id, product=p,
            qty=Decimal("2"), status=OrderStatus.READY, delivery_date=date.today(),
        )
        db.add(
            InventoryMovement(
                tenant_id=t.id, product_id=p.id, delivery_date=date.today(),
                movement_type=InventoryMovementType.PRODUCTION_OUTPUT.value,
                qty_delta=Decimal("50"), reference_type="test",
            )
        )
        await db.commit()
        t_slug, o_email, rt_id, drv_id, veh_id, ord_id = t.slug, o.email, rt.id, drv.id, veh.id, order.id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        csrf = await _login_staff(client, t_slug, o_email, "OwnerPass123!")
        payload = {
            "delivery_date": date.today().isoformat(),
            "route_id": str(rt_id),
            "driver_id": str(drv_id),
            "vehicle_id": str(veh_id),
            "order_ids": [str(ord_id)],
        }
        r1 = await client.post("/v1/admin/dispatches", headers={"X-CSRF-Token": csrf}, json=payload)
        assert r1.status_code == 201, r1.text
        r2 = await client.post("/v1/admin/dispatches", headers={"X-CSRF-Token": csrf}, json=payload)
        assert r2.status_code in (409, 422), r2.text


@pytest.mark.asyncio
async def test_neg_09_cross_driver_delivery_forbidden_403():
    """Scenario 9: Driver B cannot confirm delivery assigned to Driver A (403)."""
    async with get_session_factory()() as db:
        t, o, c, loc, p = await _make_tenant(db, "neg9")
        u_a = await _add_member(db, t.id, f"da@{t.slug}.kz", "DA", "DriverPass123!", Role.DRIVER)
        u_b = await _add_member(db, t.id, f"db@{t.slug}.kz", "DB", "DriverPass123!", Role.DRIVER)
        da = Driver(tenant_id=t.id, user_id=u_a.id, full_name="Driver A", phone="+7701")
        db_drv = Driver(tenant_id=t.id, user_id=u_b.id, full_name="Driver B", phone="+7702")
        rt = Route(tenant_id=t.id, code="R1", name="Center")
        db.add_all([da, db_drv, rt])
        order, oi = await _make_order_with_item(
            db, tenant_id=t.id, customer_id=c.id, location_id=loc.id, product=p,
            qty=Decimal("1"), status=OrderStatus.DISPATCHED, delivery_date=date.today(),
        )
        disp = Dispatch(
            tenant_id=t.id, dispatch_number=f"DSP-{uuid.uuid4().hex[:6]}",
            delivery_date=date.today(), route_id=rt.id, driver_id=da.id, status="IN_TRANSIT",
        )
        db.add(disp)
        await db.flush()
        db.add(
            DispatchItem(
                tenant_id=t.id, dispatch_id=disp.id, order_id=order.id, stop_order=1,
            )
        )
        await db.commit()
        t_slug, ub_email, ord_id, disp_id, oi_id = t.slug, u_b.email, order.id, disp.id, oi.id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        csrf_b = await _login_staff(client, t_slug, ub_email, "DriverPass123!")
        r = await client.post(
            "/v1/driver/deliveries",
            headers={"X-CSRF-Token": csrf_b, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "order_id": str(ord_id),
                "dispatch_id": str(disp_id),
                "status": "DELIVERED_FULL",
                "items": [{"order_item_id": str(oi_id), "delivered_qty": "1"}],
            },
        )
        assert r.status_code == 403, r.text


@pytest.mark.asyncio
async def test_neg_10_and_11_over_return_422_and_double_approve_409():
    """Scenarios 10 & 11: Over-return rejected (422) and double return approval rejected (409)."""
    async with get_session_factory()() as db:
        t, o, c, loc, p = await _make_tenant(db, "neg10")
        order, oi = await _make_order_with_item(
            db, tenant_id=t.id, customer_id=c.id, location_id=loc.id, product=p,
            qty=Decimal("5"), status=OrderStatus.DELIVERED, delivery_date=date.today(),
        )
        drv = Driver(tenant_id=t.id, user_id=o.id, full_name="D10", phone="+7701")
        db.add(drv)
        await db.flush()
        disp = Dispatch(
            tenant_id=t.id, dispatch_number=f"DSP-{uuid.uuid4().hex[:6]}",
            delivery_date=date.today(), driver_id=drv.id, status="COMPLETED",
        )
        db.add(disp)
        await db.flush()
        deliv = Delivery(
            tenant_id=t.id, dispatch_id=disp.id, order_id=order.id, driver_id=drv.id,
            status="DELIVERED_FULL", delivered_subtotal=Decimal("1000.00"),
            delivered_total=Decimal("1000.00"),
        )
        db.add(deliv)
        await db.flush()
        di = DeliveryItem(
            tenant_id=t.id, delivery_id=deliv.id, order_item_id=oi.id, product_id=p.id,
            ordered_qty=Decimal("5"), delivered_qty=Decimal("5"),
            unit_price_snapshot=Decimal("200.00"), line_total=Decimal("1000.00"),
        )
        db.add(di)
        await db.commit()
        tid, oid, deliv_id, di_id = t.id, o.id, deliv.id, di.id

        # Scenario 10: Over-return (6 > 5) -> 422 RETURN_EXCEEDS_DELIVERED
        with pytest.raises(AppError) as exc10:
            await create_return(
                db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
                payload=ReturnCreateRequest(
                    delivery_id=deliv_id, return_type=ReturnType.PRIOR_DELIVERY.value, reason="Stale bread",
                    items=[ReturnItemCreate(delivery_item_id=di_id, returned_qty=Decimal("6"), condition=ReturnCondition.STALE.value)],
                ),
            )
        assert exc10.value.status_code == 422
        assert exc10.value.code == "RETURN_EXCEEDS_DELIVERED"

        # Valid return of 2, then approve twice -> Scenario 11: 409
        ret = await create_return(
            db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
            payload=ReturnCreateRequest(
                delivery_id=deliv_id, return_type=ReturnType.PRIOR_DELIVERY.value, reason="Stale bread",
                items=[ReturnItemCreate(delivery_item_id=di_id, returned_qty=Decimal("2"), condition=ReturnCondition.STALE.value)],
            ),
        )
        await approve_return(db, tenant_id=tid, return_id=ret.id, actor_user_id=oid, actor_role=Role.OWNER.value)

        with pytest.raises(AppError) as exc11:
            await approve_return(db, tenant_id=tid, return_id=ret.id, actor_user_id=oid, actor_role=Role.OWNER.value)
        assert exc11.value.status_code == 409


@pytest.mark.asyncio
async def test_neg_12_double_ledger_reversal_rejected_409():
    """Scenario 12: Reversing the same financial_ledger entry twice returns 409 ALREADY_REVERSED."""
    async with get_session_factory()() as db:
        t, o, c, _, _ = await _make_tenant(db, "neg12")
        entry = await post_ledger_entry(
            db, tenant_id=t.id, customer_id=c.id,
            operation_type=LedgerOperationType.DELIVERY_CHARGE,
            amount_signed=Decimal("500.00"), effective_date=date.today(),
            reason="Initial charge", created_by_user_id=o.id,
        )
        await db.commit()
        tid, oid, entry_id = t.id, o.id, entry.id

        await reverse_ledger_entry(
            db, tenant_id=tid, entry_id=entry_id,
            actor_user_id=oid, actor_role=Role.OWNER.value, reason="Error correction",
        )
        with pytest.raises(AppError) as exc12:
            await reverse_ledger_entry(
                db, tenant_id=tid, entry_id=entry_id,
                actor_user_id=oid, actor_role=Role.OWNER.value, reason="Second attempt",
            )
        assert exc12.value.status_code == 409
        assert exc12.value.code == "ALREADY_REVERSED"


@pytest.mark.asyncio
async def test_neg_13_block_order_credit_limit_rejected_422():
    """Scenario 13: Customer with BLOCK_ORDER policy exceeding credit_limit is rejected (422)."""
    async with get_session_factory()() as db:
        t, o, c, loc, p = await _make_tenant(db, "neg13")
        p_id, loc_id = p.id, loc.id
        db.add(
            CustomerCreditSettings(
                tenant_id=t.id,
                customer_id=c.id,
                credit_limit=Decimal("500.00"),
                payment_term_days=7,
                credit_policy=CreditPolicy.BLOCK_ORDER.value,
            )
        )
        await db.commit()
        link_res = await issue_customer_access_link(
            db, tenant_id=t.id, customer_id=c.id, expires_in_days=30,
            actor_user_id=o.id, actor_role=Role.OWNER.value,
        )
        raw_token = link_res.raw_token

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_tok = await client.post("/v1/customer/session", json={"token": raw_token})
        assert r_tok.status_code == 200
        cust_csrf = client.cookies.get("tandyr_cust_csrf")

        # 5 * 200 = 1000 KZT > 500 KZT limit
        r_q = await client.post(
            "/v1/customer/quotes",
            headers={"X-CSRF-Token": cust_csrf},
            json={"items": [{"product_id": str(p_id), "qty": "5"}]},
        )
        assert r_q.status_code == 200, r_q.text
        r_ord = await client.post(
            "/v1/customer/orders",
            headers={"X-CSRF-Token": cust_csrf, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "quote_id": r_q.json()["id"],
                "customer_location_id": str(loc_id),
                "delivery_date": (date.today() + timedelta(days=3)).isoformat(),
                "payment_method": "CASH",
                "items": [{"product_id": str(p_id), "qty": "5"}],
            },
        )
        assert r_ord.status_code == 409, r_ord.text
        assert r_ord.json()["code"] == "CREDIT_LIMIT_EXCEEDED"


@pytest.mark.asyncio
async def test_neg_14_revoked_link_and_invalid_csrf_rejected():
    """Scenario 14: Revoked customer access link (401/403) and missing CSRF on staff mutation (403)."""
    async with get_session_factory()() as db:
        t, o, c, _, _ = await _make_tenant(db, "neg14")
        t_slug, o_email = t.slug, o.email
        link_res = await issue_customer_access_link(
            db, tenant_id=t.id, customer_id=c.id, expires_in_days=30,
            actor_user_id=o.id, actor_role=Role.OWNER.value,
        )
        raw_token = link_res.raw_token
        await revoke_customer_access_links(
            db, tenant_id=t.id, customer_id=c.id, reason="Test revoke",
            actor_user_id=o.id, actor_role=Role.OWNER.value,
        )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_link = await client.post("/v1/customer/session", json={"token": raw_token})
        assert r_link.status_code in (401, 403)

        await _login_staff(client, t_slug, o_email, "OwnerPass123!")
        r_csrf = await client.post(
            "/v1/admin/products",
            json={
                "sku": "NO-CSRF",
                "name_ru": "X",
                "name_kk": "X",
                "unit": "PIECE",
                "base_price": "100.00",
            },
        )
        assert r_csrf.status_code == 403
