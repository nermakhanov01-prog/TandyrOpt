from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.api.admin_finance import _collections
from app.core.database import close_db, get_session_factory
from app.core.exports import build_pdf, safe_cell
from app.core.jobs import run_daily_reminders_once
from app.core.models import BackgroundJob
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.finance.models import CashCollection, LedgerOperationType
from app.domains.finance.service import post_ledger_entry
from app.domains.tenants.models import Tenant, TenantSettings
from app.main import create_app

PWD = "Password123!"
_HASH = hash_password(PWD)


class Api:
    def __init__(self, client: AsyncClient, csrf: str = ""):
        self.c, self.csrf = client, csrf

    async def req(self, method, path, json=None, expect=None, **headers):
        h = {"X-CSRF-Token": self.csrf, **headers}
        r = await self.c.request(method, path, json=json, headers=h)
        if expect is not None:
            assert r.status_code == expect, r.text
        return r

    async def ok(self, method, path, json=None, **headers):
        r = await self.req(method, path, json, **headers)
        assert r.status_code < 300, r.text
        return r.json()


class Env:
    def __init__(self, app, tenant_id, slug, users):
        self.app, self.tenant_id, self.slug, self.users = app, tenant_id, slug, users
        self.clients: list[AsyncClient] = []

    def client(self) -> AsyncClient:
        c = AsyncClient(transport=ASGITransport(app=self.app), base_url="http://testserver")
        self.clients.append(c)
        return c

    async def login(self, role: str) -> Api:
        c = self.client()
        r = await c.post("/v1/auth/login", json={"email": self.users[role][0], "password": PWD, "tenant_slug": self.slug})
        assert r.status_code == 200, r.text
        return Api(c, r.json()["csrf_token"])

    async def customer_session(self, owner: Api, cid: str) -> Api:
        link = await owner.ok("POST", f"/v1/admin/customers/{cid}/access-link", {})
        c = self.client()
        r = await c.post("/v1/customer/session", json={"token": link["raw_token"]})
        assert r.status_code == 200, r.text
        return Api(c, r.json()["csrf_token"])


@pytest.fixture
async def env():
    slug = f"rem-{uuid.uuid4().hex[:8]}"
    users = {}
    async with get_session_factory()() as db:
        t = Tenant(slug=slug, name=slug)
        db.add(t)
        await db.flush()
        db.add(TenantSettings(tenant_id=t.id))
        for role in (Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.ACCOUNTANT, Role.DRIVER, Role.BAKER):
            email = f"{role.value.lower()}-{slug}@test.kz"
            u = User(email=email, full_name=role.value, password_hash=_HASH)
            db.add(u)
            await db.flush()
            db.add(TenantMembership(tenant_id=t.id, user_id=u.id, role=role.value))
            users[role.value] = (email, u.id)
        await db.commit()
        tid = t.id
    e = Env(create_app(), tid, slug, users)
    e.owner = await e.login("OWNER")
    cat = await e.owner.ok("POST", "/v1/admin/product-categories", {"slug": "bread", "name_ru": "Хлеб", "name_kk": "Нан"})
    e.prod = await e.owner.ok("POST", "/v1/admin/products", {
        "category_id": cat["id"], "sku": "NAN", "name_ru": "Лепешка", "name_kk": "Нан", "unit": "PIECE",
        "qty_precision": 0, "base_price": "100.00", "cost_price": "40.00", "min_order_qty": "1", "qty_step": "1",
    })
    e.cust = await new_customer(e.owner)
    yield e
    for c in e.clients:
        await c.aclose()
    await close_db()


async def new_customer(api: Api, **extra) -> dict:
    n = uuid.uuid4().int % 10_000_000
    return await api.ok("POST", "/v1/admin/customers", {
        "shop_name": f"Магазин {n}", "contact_person": "Ержан", "phone": f"+7701{n:07d}",
        "locations": [{"label": "Т1", "address": "ул. Абая 1", "is_primary": True}], **extra,
    })


def day(offset=2) -> str:
    return (datetime.now(UTC).date() + timedelta(days=offset)).isoformat()


def order_body(e: Env, qty="10", cust=None, **extra) -> dict:
    c = cust or e.cust
    return {"customer_id": c["id"], "customer_location_id": c["locations"][0]["id"], "delivery_date": day(),
            "payment_method": "CASH", "items": [{"product_id": e.prod["id"], "qty": qty}], **extra}


async def charge(e: Env, amount: str, due_offset=-10, cid=None):
    async with get_session_factory()() as db:
        d = datetime.now(UTC).date() + timedelta(days=due_offset)
        entry = await post_ledger_entry(
            db, tenant_id=e.tenant_id, customer_id=uuid.UUID(cid or e.cust["id"]),
            operation_type=LedgerOperationType.DELIVERY_CHARGE, amount_signed=Decimal(amount),
            effective_date=d, due_date=d, reason="test charge",
        )
        await db.commit()
        return str(entry.id)


async def aging(e: Env) -> dict:
    rows = await e.owner.ok("GET", "/v1/admin/debts/aging")
    return next(r for r in rows if r["customer_id"] == e.cust["id"])


async def dispatch_order(e: Env, qty="10"):
    o = e.owner
    drv = await o.ok("POST", "/v1/admin/drivers", {"full_name": "Водитель", "phone": "+77010000000",
                                                    "user_id": str(e.users["DRIVER"][1])})
    order = await o.ok("POST", "/v1/admin/orders", order_body(e, qty))
    plan = await o.ok("POST", "/v1/admin/production/plans/generate", {"delivery_date": day()})
    await o.ok("POST", f"/v1/admin/production/plans/{plan['id']}/batches",
               {"product_id": e.prod["id"], "produced_qty": qty})
    await o.ok("POST", f"/v1/admin/production/plans/{plan['id']}/complete")
    disp = await o.ok("POST", "/v1/admin/dispatches", {"delivery_date": day(), "driver_id": drv["id"],
                                                       "order_ids": [order["id"]]})
    return drv, order, disp


@pytest.mark.asyncio
async def test_advance_covers_later_charge_and_reversal_reallocates(env):
    o = env.owner
    await o.ok("POST", "/v1/admin/payments", {"customer_id": env.cust["id"], "method": "CASH", "amount": "1000",
                                              "auto_confirm": True, "payment_date": day(-20)})
    await charge(env, "1000")
    row = await aging(env)
    assert Decimal(row["balance"]) == 0
    assert Decimal(row["total_overdue"]) == 0

    second = await charge(env, "500", -5)
    assert Decimal((await aging(env))["total_overdue"]) == 500
    await o.ok("POST", f"/v1/admin/ledger/{second}/reverse", {"reason": "ошибка"})
    assert Decimal((await aging(env))["total_overdue"]) == 0


@pytest.mark.asyncio
async def test_payment_authority_rejection_and_idempotency(env):
    op = await env.login("OPERATOR")
    body = {"customer_id": env.cust["id"], "method": "CASH", "amount": "100"}
    await op.req("POST", "/v1/admin/payments", {**body, "auto_confirm": True}, expect=403)
    pay = await op.ok("POST", "/v1/admin/payments", body, **{"Idempotency-Key": "k1"})
    assert pay["status"] == "PENDING"
    await op.req("POST", "/v1/admin/payments", {**body, "amount": "200"}, expect=409, **{"Idempotency-Key": "k1"})
    await op.req("POST", f"/v1/admin/payments/{pay['id']}/confirm", expect=403)
    acc = await env.login("ACCOUNTANT")
    rej = await acc.ok("POST", f"/v1/admin/payments/{pay['id']}/reject", {"reason": "нет денег"})
    assert rej["status"] == "REJECTED"
    await acc.req("POST", f"/v1/admin/payments/{pay['id']}/confirm", expect=409)
    await op.req("POST", "/v1/admin/payments", {**body, "amount": "0.001"}, expect=422)
    await op.req("POST", "/v1/admin/payments", body, expect=422, **{"Idempotency-Key": "x" * 200})


@pytest.mark.asyncio
async def test_concurrent_payments_do_not_deadlock(env):
    body = {"customer_id": env.cust["id"], "method": "CASH", "amount": "10", "auto_confirm": True}
    res = await asyncio.gather(*[env.owner.req("POST", "/v1/admin/payments", body) for _ in range(8)])
    assert [r.status_code for r in res] == [201] * 8, [r.text for r in res]
    bal = await env.owner.ok("GET", f"/v1/admin/customers/{env.cust['id']}/balance")
    assert Decimal(bal["balance"]) == -80


@pytest.mark.asyncio
async def test_adjustments_refund_and_explicit_allocation(env):
    o = env.owner
    cid = env.cust["id"]
    adj = {"customer_id": cid, "operation_type": "OPENING_BALANCE", "amount": "300", "direction": "CREDIT",
           "reason": "начальный аванс"}
    a1 = await o.ok("POST", "/v1/admin/ledger/manual-adjustment", adj, **{"Idempotency-Key": "a1"})
    a2 = await o.ok("POST", "/v1/admin/ledger/manual-adjustment", adj, **{"Idempotency-Key": "a1"})
    assert a1["id"] == a2["id"] and Decimal(a1["amount_signed"]) == -300
    await o.req("POST", "/v1/admin/ledger/manual-adjustment",
                {**adj, "operation_type": "REFUND", "amount": "400"}, expect=422)
    await o.ok("POST", "/v1/admin/ledger/manual-adjustment", {**adj, "operation_type": "REFUND", "amount": "300"})
    ch = await charge(env, "100")
    await o.req("POST", "/v1/admin/payments", {
        "customer_id": cid, "method": "CASH", "amount": "200", "allocation_mode": "EXPLICIT",
        "explicit_allocations": [{"charge_ledger_entry_id": ch, "allocated_amount": "150"}],
    }, expect=422)


@pytest.mark.asyncio
async def test_credit_control_on_manual_and_edited_orders(env):
    o = env.owner
    cid = env.cust["id"]
    await o.ok("PATCH", f"/v1/admin/customers/{cid}", {"credit_settings": {"credit_limit": "1500"}})
    c = await o.ok("PATCH", f"/v1/admin/customers/{cid}",
                   {"credit_settings": {"credit_policy": "REQUIRE_MANAGER_APPROVAL"}})
    assert Decimal(c["credit_settings"]["credit_limit"]) == 1500

    op = await env.login("OPERATOR")
    await op.req("PATCH", f"/v1/admin/customers/{cid}", {"credit_settings": {"credit_limit": "99999"}}, expect=403)
    order = await op.ok("POST", "/v1/admin/orders", order_body(env, "20"))
    assert order["status"] == "SUBMITTED" and order["requires_credit_approval"]
    r = await op.req("POST", f"/v1/admin/orders/{order['id']}/transition", {"to_status": "CONFIRMED"}, expect=403)
    assert r.json()["code"] == "CREDIT_APPROVAL_REQUIRED"
    acc = await env.login("ACCOUNTANT")
    done = await acc.ok("POST", f"/v1/admin/orders/{order['id']}/transition", {"to_status": "CONFIRMED"})
    assert done["status"] == "CONFIRMED"

    await o.ok("PATCH", f"/v1/admin/customers/{cid}", {"credit_settings": {"credit_policy": "BLOCK_ORDER"}})
    r = await op.req("POST", "/v1/admin/orders", order_body(env, "1"), expect=409)
    assert r.json()["code"] == "CREDIT_LIMIT_EXCEEDED"
    await o.ok("POST", f"/v1/admin/customers/{cid}/credit-override", {"hours": 2, "reason": "договорённость"})
    await op.ok("POST", "/v1/admin/orders", order_body(env, "1"))


@pytest.mark.asyncio
async def test_customer_order_quote_edit_and_statement(env):
    o = env.owner
    cid = env.cust["id"]
    await o.ok("PATCH", f"/v1/admin/customers/{cid}", {
        "step_up_pin": "1234", "credit_settings": {"credit_limit": "2000", "credit_policy": "BLOCK_ORDER"}})
    cs = await env.customer_session(o, cid)
    cat = await cs.ok("GET", "/v1/customer/catalog")
    items = [{"product_id": env.prod["id"], "qty": "10"}]
    body = {"customer_location_id": env.cust["locations"][0]["id"], "delivery_date": cat["available_delivery_dates"][0],
            "payment_method": "CASH", "items": items}
    r = await cs.req("POST", "/v1/customer/orders", body, expect=422)
    assert r.json()["code"] == "QUOTE_REQUIRED"
    q = await cs.ok("POST", "/v1/customer/quotes", {"items": items})
    order = await cs.ok("POST", "/v1/customer/orders", {**body, "quote_id": q["id"]})

    await o.ok("PATCH", f"/v1/admin/products/{env.prod['id']}", {"base_price": "150.00"})
    edited = await cs.ok("PATCH", f"/v1/customer/orders/{order['id']}", {"comment": "к 8 утра"})
    assert Decimal(edited["total_amount"]) == Decimal(order["total_amount"])

    big = [{"product_id": env.prod["id"], "qty": "30"}]
    q2 = await cs.ok("POST", "/v1/customer/quotes", {"items": big})
    r = await cs.req("PATCH", f"/v1/customer/orders/{order['id']}", {"items": big, "quote_id": q2["id"]}, expect=409)
    assert r.json()["code"] == "CREDIT_LIMIT_EXCEEDED"

    await cs.req("GET", "/v1/customer/statement", expect=403)
    await cs.ok("POST", "/v1/customer/step-up", {"pin": "1234"})
    st = await cs.ok("GET", "/v1/customer/statement")
    assert Decimal(st["balance"]) == 0


@pytest.mark.asyncio
async def test_dispatch_delivery_cash_and_returns(env):
    o = env.owner
    cid = env.cust["id"]
    pl = await o.ok("POST", "/v1/admin/pricing/price-lists", {
        "code": "disc", "name": "Скидка", "volume_discount_tiers": [{"min_total": "1", "percent": "10"}]})
    await o.ok("PUT", f"/v1/admin/pricing/customers/{cid}/price-list", {"price_list_id": pl["id"]})
    drv, order, disp = await dispatch_order(env)
    r = await o.req("POST", f"/v1/admin/orders/{order['id']}/transition", {"to_status": "DELIVERED"}, expect=409)
    assert r.json()["code"] == "USE_DISPATCH_WORKFLOW"

    d = await env.login("DRIVER")
    item = order["items"][0]["id"]
    base = {"dispatch_id": disp["id"], "order_id": order["id"]}
    await d.req("POST", "/v1/driver/deliveries", {**base, "status": "DELIVERED_FULL",
                                                  "items": [{"order_item_id": item, "delivered_qty": "0"}]}, expect=422)
    dlv = await d.ok("POST", "/v1/driver/deliveries", {**base, "status": "DELIVERED_FULL",
                                                       "items": [{"order_item_id": item, "delivered_qty": "10"}]})
    assert Decimal(dlv["delivered_total"]) == 900
    assert (await d.ok("GET", "/v1/driver/dispatches"))[0]["status"] == "COMPLETED"

    other = await new_customer(o)
    await d.req("POST", "/v1/admin/cash-collections", {"dispatch_id": disp["id"], "customer_id": other["id"],
                                                       "amount": "100"}, expect=403)
    cc = await d.ok("POST", "/v1/admin/cash-collections", {"dispatch_id": disp["id"], "customer_id": cid,
                                                           "order_id": order["id"], "amount": "900"})
    assert len(await d.ok("GET", "/v1/admin/my-cash-collections")) == 1
    async with get_session_factory()() as db:
        assert len(await _collections(db, select(CashCollection).where(CashCollection.tenant_id == env.tenant_id), 1)) == 1
    pays = await o.ok("GET", f"/v1/admin/payments?customer_id={cid}")
    assert pays[0]["status"] == "PENDING"

    detail = await d.ok("GET", f"/v1/driver/deliveries/{dlv['id']}")
    di = detail["items"][0]
    assert Decimal(di["returnable_qty"]) == 10
    ret_body = {"delivery_id": dlv["id"], "reason": "брак", "return_type": "CURRENT_DELIVERY",
                "items": [{"delivery_item_id": di["id"], "returned_qty": "2", "condition": "DEFECT"}]}
    ret = await d.ok("POST", "/v1/admin/returns", ret_body)
    assert Decimal(ret["total_credit_amount"]) == 180
    await o.ok("POST", f"/v1/admin/returns/{ret['id']}/approve")

    await o.ok("PATCH", f"/v1/admin/customers/{cid}", {"credit_settings": {"return_credit_policy": "NO_FINANCIAL_RETURN"}})
    ret2 = await o.ok("POST", "/v1/admin/returns", ret_body)
    assert Decimal(ret2["total_credit_amount"]) == 0
    await o.ok("POST", f"/v1/admin/returns/{ret2['id']}/approve")
    await o.ok("PATCH", f"/v1/admin/customers/{cid}", {"credit_settings": {"returns_allowed": False}})
    r = await o.req("POST", "/v1/admin/returns", ret_body, expect=422)
    assert r.json()["code"] == "RETURNS_NOT_ALLOWED"

    await o.ok("POST", f"/v1/admin/payments/{cc['payment_id']}/confirm")
    assert (await o.ok("GET", f"/v1/admin/orders/{order['id']}"))["payment_status"] in ("PAID", "OVERPAID")
    ho = await o.ok("POST", "/v1/admin/cash-handovers", {"driver_id": drv["id"], "actual_amount": "900"})
    assert Decimal(ho["discrepancy_amount"]) == 0

    for code in await o.ok("GET", "/v1/admin/reports"):
        rep = await o.ok("GET", f"/v1/admin/reports/{code}?date_from={day(-5)}&date_to={day(5)}&customer_id={cid}")
        assert rep["columns"]
    assert (await o.ok("GET", "/v1/admin/dashboard"))["pending_payments_count"] == 0

    route = await o.ok("POST", "/v1/admin/routes", {"code": "R1", "name": "Центр", "default_driver_id": drv["id"]})
    period = f"date_from={day(-5)}&date_to={day(5)}"
    for code in await o.ok("GET", "/v1/admin/reports"):
        rep = await o.ok("GET", f"/v1/admin/reports/{code}?{period}&customer_id={cid}&route_id={route['id']}"
                                f"&driver_id={drv['id']}&product_id={env.prod['id']}")
        assert rep["columns"]
    rep = await o.ok("GET", f"/v1/admin/reports/routes?{period}&route_id={route['id']}")
    assert [r["route_code"] for r in rep["rows"]] == ["R1"]
    rep = await o.ok("GET", f"/v1/admin/reports/products?{period}&driver_id={drv['id']}&product_id={env.prod['id']}")
    assert Decimal(rep["rows"][0]["delivered_qty"]) == 10
    await o.req("GET", "/v1/admin/reports/unknown", expect=404)
    await o.req("GET", f"/v1/admin/reports/customers?date_from={day(5)}&date_to={day(1)}", expect=422)
    await o.req("GET", f"/v1/admin/reports/customers?date_from={day(-900)}&date_to={day(1)}", expect=422)


@pytest.mark.asyncio
async def test_shortage_auto_allocation_and_stock(env):
    o = env.owner
    order = await o.ok("POST", "/v1/admin/orders", order_body(env, "10"))
    plan = await o.ok("POST", "/v1/admin/production/plans/generate", {"delivery_date": day()})
    assert order["id"] in plan["linked_order_ids"]
    await o.ok("POST", f"/v1/admin/production/plans/{plan['id']}/batches",
               {"product_id": env.prod["id"], "produced_qty": "6"})
    await o.ok("POST", f"/v1/admin/production/plans/{plan['id']}/complete")
    got = await o.ok("GET", f"/v1/admin/orders/{order['id']}")
    assert Decimal(got["items"][0]["allocated_qty"]) == 6
    adj = {"product_id": env.prod["id"], "delivery_date": day(), "qty_delta": "2", "movement_type": "WRITEOFF",
           "reason": "списали"}
    await o.ok("POST", "/v1/admin/production/stock/adjust", adj)
    stock = await o.ok("GET", f"/v1/admin/production/stock?delivery_date={day()}")
    assert Decimal(stock[0]["available_qty"]) == 4
    await o.req("POST", "/v1/admin/production/stock/adjust", {**adj, "qty_delta": "100"}, expect=422)


@pytest.mark.asyncio
async def test_security_sessions_staff_and_visibility(env):
    admin = await env.login("ADMIN")
    await admin.req("POST", "/v1/admin/staff", {"email": f"x-{env.slug}@test.kz", "full_name": "XX",
                                                "password": PWD, "role": "OWNER"}, expect=403)
    await admin.req("PATCH", f"/v1/admin/staff/{env.users['OWNER'][1]}", {"is_active": False}, expect=403)

    op = await env.login("OPERATOR")
    await op.req("GET", "/v1/admin/reports", expect=403)
    prods = await op.ok("GET", "/v1/admin/products")
    assert prods[0]["cost_price"] is None

    op.c.cookies.delete("tandyr_staff_session")
    await op.req("GET", "/v1/auth/me", expect=401)
    await op.ok("POST", "/v1/auth/refresh")
    await op.ok("GET", "/v1/auth/me")

    refresh = op.c.cookies.get("tandyr_staff_refresh")
    op.c.cookies.set("tandyr_staff_session", refresh)
    await op.req("GET", "/v1/auth/me", expect=401)
    op.c.cookies.clear()

    op2 = await env.login("OPERATOR")
    await env.owner.ok("PATCH", f"/v1/admin/staff/{env.users['OPERATOR'][1]}", {"is_active": False})
    r = await op2.req("GET", "/v1/auth/me")
    assert r.status_code in (401, 403)

    token = admin.c.cookies.get("tandyr_staff_session")
    await admin.ok("POST", "/v1/auth/logout")
    replay = env.client()
    replay.cookies.set("tandyr_staff_session", token)
    assert (await replay.get("/v1/auth/me")).status_code == 401

    await env.owner.req("PATCH", "/v1/admin/settings", {"timezone": None}, expect=422)
    r = await env.owner.req("GET", "/v1/auth/me", expect=200, **{"X-Request-ID": "x" * 200})
    assert len(r.headers["x-request-id"]) <= 64


@pytest.mark.asyncio
async def test_reminders_dedupe_and_daily_job(env):
    o = env.owner
    await o.ok("PATCH", f"/v1/admin/customers/{env.cust['id']}", {"locale": "kk"})
    await charge(env, "500")
    first = await o.ok("POST", "/v1/admin/debts/reminders/generate")
    assert len(first) == 1 and first[0]["locale"] == "kk"
    assert await o.ok("POST", "/v1/admin/debts/reminders/generate") == []
    await o.ok("PATCH", f"/v1/admin/notifications/{first[0]['id']}", {"status": "SENT"})
    await run_daily_reminders_once()
    async with get_session_factory()() as db:
        jobs = (await db.execute(select(BackgroundJob).where(BackgroundJob.tenant_id == env.tenant_id))).scalars().all()
    assert len(jobs) == 1


def test_exports_are_safe_and_embed_font():
    assert safe_cell("=1+1").startswith("'")
    assert safe_cell("-12.50") == "-12.50"
    pdf = build_pdf("Отчёт", ["Клиент"], [["Магазин"]])
    assert b"DejaVu" in pdf


@pytest.mark.asyncio
async def test_finance_edge_cases(env):
    o = env.owner
    cid = env.cust["id"]
    ghost = str(uuid.uuid4())
    adj = {"customer_id": cid, "operation_type": "ADJUSTMENT", "amount": "100", "direction": "CREDIT", "reason": "тест"}
    await o.req("POST", "/v1/admin/ledger/manual-adjustment", {**adj, "direction": None}, expect=422)
    await o.ok("POST", "/v1/admin/ledger/manual-adjustment", adj, **{"Idempotency-Key": "x1"})
    await o.req("POST", "/v1/admin/ledger/manual-adjustment", {**adj, "amount": "50"}, expect=409,
                **{"Idempotency-Key": "x1"})
    refund = {**adj, "operation_type": "REFUND"}
    r1 = await o.ok("POST", "/v1/admin/ledger/manual-adjustment", refund, **{"Idempotency-Key": "r1"})
    r2 = await o.ok("POST", "/v1/admin/ledger/manual-adjustment", refund, **{"Idempotency-Key": "r1"})
    assert r1["id"] == r2["id"]

    ch = await charge(env, "100")
    explicit = {"customer_id": cid, "method": "CASH", "amount": "60", "allocation_mode": "EXPLICIT",
                "explicit_allocations": [{"charge_ledger_entry_id": ch, "allocated_amount": "60"}]}
    op = await env.login("OPERATOR")
    await op.req("POST", "/v1/admin/payments", explicit, expect=403)
    await o.ok("POST", "/v1/admin/payments", {**explicit, "auto_confirm": True})
    await o.req("POST", "/v1/admin/payments", explicit, expect=422)
    await o.req("POST", "/v1/admin/payments", {"customer_id": cid, "order_id": ghost, "method": "CASH",
                                               "amount": "1"}, expect=404)

    await o.req("POST", "/v1/admin/cash-collections", {"driver_id": ghost, "customer_id": cid, "amount": "1"},
                expect=404)
    await o.req("POST", "/v1/admin/cash-handovers", {"driver_id": ghost, "actual_amount": "1"}, expect=404)
    drv, order, disp = await dispatch_order(env)
    await o.req("POST", "/v1/admin/cash-handovers", {"driver_id": drv["id"], "actual_amount": "0"}, expect=409)
    cash = {"driver_id": drv["id"], "dispatch_id": disp["id"], "customer_id": cid, "order_id": order["id"],
            "amount": "100"}
    c1 = await o.ok("POST", "/v1/admin/cash-collections", cash)
    await o.ok("POST", f"/v1/admin/payments/{c1['payment_id']}/reject", {"reason": "ошибка"})
    c2 = await o.ok("POST", "/v1/admin/cash-collections", cash)
    await o.ok("POST", f"/v1/admin/payments/{c2['payment_id']}/confirm")
    entry = next(e for e in await o.ok("GET", f"/v1/admin/ledger?customer_id={cid}") if e["payment_id"] == c2["payment_id"])
    await o.ok("POST", f"/v1/admin/ledger/{entry['id']}/reverse", {"reason": "ошибка"})
    cols = await o.ok("GET", f"/v1/admin/cash-collections?driver_id={drv['id']}")
    assert {c["status"] for c in cols} == {"CANCELLED"}
    assert await o.ok("GET", "/v1/admin/cash-handovers") == []


@pytest.mark.asyncio
async def test_pricing_admin_paths(env):
    from app.domains.pricing.service import _is_window_active

    now = datetime.now(UTC)
    assert not _is_window_active(now, now + timedelta(days=1), None)
    assert not _is_window_active(now, None, now - timedelta(days=1))
    o = env.owner
    ghost = str(uuid.uuid4())
    base = "/v1/admin/pricing"
    pl = await o.ok("POST", f"{base}/price-lists", {"code": "main", "name": "Main"})
    assert len(await o.ok("GET", f"{base}/price-lists")) == 1
    upd = await o.ok("PATCH", f"{base}/price-lists/{pl['id']}", {"name": " Main 2", "is_active": True})
    assert upd["name"] == "Main 2"
    await o.req("PATCH", f"{base}/price-lists/{ghost}", {"name": "x"}, expect=404)
    item = [{"product_id": env.prod["id"], "unit_price": "90"}]
    await o.ok("PUT", f"{base}/price-lists/{pl['id']}/items", item)
    await o.req("PUT", f"{base}/price-lists/{ghost}/items", item, expect=404)
    await o.req("PUT", f"{base}/price-lists/{pl['id']}/items", [{"product_id": ghost, "unit_price": "1"}], expect=404)
    cp = {"customer_id": env.cust["id"], "product_id": env.prod["id"], "unit_price": "80"}
    await o.req("PUT", f"{base}/customer-prices", {**cp, "customer_id": ghost}, expect=404)
    await o.req("PUT", f"{base}/customer-prices", {**cp, "product_id": ghost}, expect=404)
    made = await o.ok("PUT", f"{base}/customer-prices", cp)
    assert len(await o.ok("GET", f"{base}/customer-prices")) == 1
    await o.req("DELETE", f"{base}/customer-prices/{made['id']}", expect=204)
    await o.req("DELETE", f"{base}/customer-prices/{made['id']}", expect=404)
    await o.req("PUT", f"{base}/customers/{ghost}/price-list", {"price_list_id": None}, expect=404)
    await o.req("PUT", f"{base}/customers/{env.cust['id']}/price-list", {"price_list_id": ghost}, expect=404)
    await o.req("PUT", f"{base}/customer-groups/{ghost}/price-list", {"price_list_id": None}, expect=404)
    grp = await o.ok("POST", "/v1/admin/customer-groups", {"code": "vip", "name_ru": "VIP", "name_kk": "VIP"})
    await o.req("PUT", f"{base}/customer-groups/{grp['id']}/price-list", {"price_list_id": ghost}, expect=404)


@pytest.mark.asyncio
async def test_order_edit_paths_and_logistics_setup(env):
    o = env.owner
    cid = env.cust["id"]
    vehicle = await o.ok("POST", "/v1/admin/vehicles", {"plate_number": "777AAA02", "model": "Porter"})
    drv = await o.ok("POST", "/v1/admin/drivers", {"full_name": "Водитель", "phone": "+77010000000"})
    upd = await o.ok("PATCH", f"/v1/admin/drivers/{drv['id']}", {
        "user_id": str(env.users["DRIVER"][1]), "vehicle_id": vehicle["id"], "full_name": "Водитель 2"})
    assert upd["vehicle_id"] == vehicle["id"] and upd["full_name"] == "Водитель 2"
    await o.req("PATCH", f"/v1/admin/drivers/{uuid.uuid4()}", {"is_active": False}, expect=404)
    route = await o.ok("POST", "/v1/admin/routes", {"code": "R9", "name": "Север", "default_driver_id": drv["id"]})
    loc = await o.ok("POST", f"/v1/admin/customers/{cid}/locations",
                     {"label": "Т2", "address": "ул. Сатпаева 5", "route_id": route["id"]})
    await o.ok("PATCH", f"/v1/admin/customers/{cid}/locations/{loc['id']}", {"label": "Точка 2"})

    cs = await env.customer_session(o, cid)
    dates = (await cs.ok("GET", "/v1/customer/catalog"))["available_delivery_dates"]
    items = [{"product_id": env.prod["id"], "qty": "5"}]
    q = await cs.ok("POST", "/v1/customer/quotes", {"items": items})
    order = await cs.ok("POST", "/v1/customer/orders", {
        "customer_location_id": env.cust["locations"][0]["id"], "delivery_date": dates[0],
        "payment_method": "CASH", "items": items, "quote_id": q["id"]})
    path = f"/v1/customer/orders/{order['id']}"
    await cs.req("PATCH", path, {"customer_location_id": str(uuid.uuid4())}, expect=404)
    await cs.req("PATCH", path, {"delivery_date": day(-3)}, expect=422)
    await cs.req("PATCH", path, {"delivery_date": day(400)}, expect=422)
    await cs.req("PATCH", path, {"payment_method": "INVOICE"}, expect=422)
    edited = await cs.ok("PATCH", path, {"customer_location_id": loc["id"], "delivery_date": dates[1],
                                         "payment_method": "BANK_TRANSFER", "preferred_delivery_time": "07:00"})
    assert edited["delivery_date"] == dates[1] and edited["payment_method"] == "BANK_TRANSFER"

    apath = f"/v1/admin/orders/{order['id']}"
    assert (await o.ok("GET", apath))["route_id"] == route["id"]
    await o.req("PATCH", apath, {"customer_location_id": str(uuid.uuid4())}, expect=404)
    await o.req("PATCH", apath, {"route_id": str(uuid.uuid4())}, expect=404)
    await o.req("PATCH", apath, {"delivery_date": day(-3)}, expect=422)
    op = await env.login("OPERATOR")
    await op.req("PATCH", apath, {"delivery_date": day(-3), "reason": "перенос"}, expect=403)
    moved = await o.ok("PATCH", apath, {
        "customer_location_id": env.cust["locations"][0]["id"], "route_id": route["id"], "delivery_date": dates[0],
        "payment_method": "CASH", "preferred_delivery_time": "08:00", "comment": "срочно"})
    assert moved["route_id"] == route["id"] and moved["comment"] == "срочно"
    found = await o.ok("GET", f"/v1/admin/orders?date_from={dates[0]}&date_to={dates[0]}&status=SUBMITTED"
                              f"&customer_id={cid}&route_id={route['id']}&search={order['order_number']}")
    assert [x["id"] for x in found] == [order["id"]]

    await o.ok("PATCH", f"/v1/admin/customers/{cid}", {
        "credit_settings": {"credit_limit": "600", "credit_policy": "REQUIRE_MANAGER_APPROVAL"}})
    more = [{"product_id": env.prod["id"], "qty": "8"}]
    assert (await op.ok("PATCH", apath, {"items": more}))["requires_credit_approval"]
    await o.ok("POST", f"{apath}/transition", {"to_status": "CONFIRMED"})
    await cs.req("PATCH", path, {"comment": "поздно"}, expect=409)
    await op.req("PATCH", apath, {"items": [{"product_id": env.prod["id"], "qty": "9"}]}, expect=403)
    await o.ok("PATCH", apath, {"items": [{"product_id": env.prod["id"], "qty": "9"}]})

    shift = await o.ok("POST", "/v1/admin/production/shifts",
                       {"code": "NIGHT", "name": "Ночь", "start_time": "22:00", "end_time": "06:00"})
    assert len(await o.ok("GET", "/v1/admin/production/shifts")) == 1
    await o.req("POST", "/v1/admin/production/plans/generate",
                {"delivery_date": dates[0], "shift_id": str(uuid.uuid4())}, expect=404)
    plan = await o.ok("POST", "/v1/admin/production/plans/generate", {"delivery_date": dates[0], "shift_id": shift["id"]})
    assert [p["id"] for p in await o.ok("GET", f"/v1/admin/production/plans?delivery_date={dates[0]}")] == [plan["id"]]
    await o.req("PATCH", apath, {"delivery_date": dates[1]}, expect=409)
    await o.ok("POST", f"{apath}/transition", {"to_status": "CANCELLED", "reason": "проверка"})
    await o.req("PATCH", apath, {"comment": "x"}, expect=409)
