"""Stage 12 load test against a real Uvicorn server on the isolated tandyropt_test database.

Profile: 100 customers, 50 products, 10 drivers, 10,000 units/day, 50 concurrent buyers,
12 months of daily order and ledger history.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import statistics
import subprocess
import sys
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from datetime import time as dt_time
from decimal import Decimal

import httpx
from sqlalchemy import func, insert, select

from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.customers.models import Customer, CustomerCreditSettings, CustomerLocation
from app.domains.customers.service import issue_customer_access_link
from app.domains.dispatch.models import Driver
from app.domains.finance.models import FinancialLedgerEntry
from app.domains.orders.models import Order, OrderItem
from app.domains.products.models import Product, ProductCategory, ProductUnit
from app.domains.tenants.models import Tenant, TenantSettings

CUSTOMERS, PRODUCTS, DRIVERS, BUYERS, HISTORY_DAYS = 100, 50, 10, 50, 365
UNITS_PER_ORDER = 100
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
PWD = "LoadOwner123!"


def guard() -> None:
    for var in ("DATABASE_URL", "DATABASE_SYNC_URL"):
        if not os.environ.get(var, "").rstrip("/").endswith("/tandyropt_test"):
            sys.exit(f"{var} must point to the isolated tandyropt_test database")
    if os.environ.get("ENVIRONMENT") != "test":
        sys.exit("ENVIRONMENT must be 'test'")


def stats(values: list[float]) -> dict:
    if not values:
        return {"n": 0}
    s = sorted(values)

    def pct(p: float) -> float:
        return round(s[min(len(s) - 1, max(0, math.ceil(p / 100 * len(s)) - 1))], 1)

    return {"n": len(s), "p50": pct(50), "p95": pct(95), "p99": pct(99), "mean": round(statistics.mean(s), 1)}


class Metrics:
    def __init__(self) -> None:
        self.lat: dict[str, list[float]] = {}
        self.errors: list[str] = []

    async def call(self, c: httpx.AsyncClient, name: str, method: str, path: str, **kw):
        t0 = time.perf_counter()
        try:
            r = await c.request(method, path, **kw)
        except httpx.HTTPError as exc:
            self.errors.append(f"{name}: {exc!r}")
            return None
        self.lat.setdefault(name, []).append((time.perf_counter() - t0) * 1000)
        if r.status_code >= 300:
            self.errors.append(f"{name} {r.status_code}: {r.text[:200]}")
            return None
        return r.json()


async def seed(slug: str) -> dict:
    today = date.today()
    pwd_hash = hash_password(PWD)
    async with get_session_factory()() as db:
        tenant = Tenant(name=f"Load Bakery {slug}", slug=slug, default_currency="KZT", is_active=True)
        db.add(tenant)
        await db.flush()
        tid = tenant.id
        db.add(TenantSettings(tenant_id=tid, order_cutoff_time=dt_time(23, 59)))
        owner = User(email=f"owner@{slug}.kz", full_name="Load Owner", password_hash=pwd_hash, is_active=True)
        db.add(owner)
        await db.flush()
        db.add(TenantMembership(tenant_id=tid, user_id=owner.id, role=Role.OWNER.value))
        drivers = []
        for i in range(DRIVERS):
            u = User(email=f"driver{i}@{slug}.kz", full_name=f"Driver {i}", password_hash=pwd_hash, is_active=True)
            db.add(u)
            await db.flush()
            db.add(TenantMembership(tenant_id=tid, user_id=u.id, role=Role.DRIVER.value))
            d = Driver(tenant_id=tid, user_id=u.id, full_name=f"Driver {i}", phone=f"+7702000{i:04d}")
            db.add(d)
            await db.flush()
            drivers.append((str(d.id), u.email))
        cat = ProductCategory(tenant_id=tid, slug="bread", name_ru="Хлеб", name_kk="Нан")
        db.add(cat)
        await db.flush()
        products = [
            Product(id=uuid.uuid4(), tenant_id=tid, category_id=cat.id, sku=f"LOAD-{i:02d}", name_ru=f"Лепёшка {i}",
                    name_kk=f"Нан {i}", unit=ProductUnit.PIECE.value, base_price=Decimal("200.00"),
                    cost_price=Decimal("100.00"), min_order_qty=Decimal("1"), qty_step=Decimal("1"), is_active=True)
            for i in range(PRODUCTS)
        ]
        db.add_all(products)
        customers = []
        for i in range(CUSTOMERS):
            c = Customer(id=uuid.uuid4(), tenant_id=tid, shop_name=f"Магазин {i:03d}", contact_person=f"Buyer {i}",
                         phone=f"+7701{i:07d}", phone_normalized=f"7701{i:07d}", is_active=True)
            db.add(c)
            customers.append(c)
        await db.flush()
        locs = [CustomerLocation(id=uuid.uuid4(), tenant_id=tid, customer_id=c.id, label="Main",
                                 address=f"Алматы, ул. Абая {i}", is_primary=True, is_active=True)
                for i, c in enumerate(customers)]
        db.add_all(locs)
        db.add_all(CustomerCreditSettings(tenant_id=tid, customer_id=c.id) for c in customers)
        await db.flush()

        amount = Decimal("20000.00")
        n_orders = n_ledger = 0
        for i, (c, loc) in enumerate(zip(customers, locs, strict=True)):
            orders, items, ledger = [], [], []
            bal, seq = Decimal("0"), 0
            for back in range(HISTORY_DAYS, 0, -1):
                d = today - timedelta(days=back)
                ts = datetime.combine(d, dt_time(6), tzinfo=UTC)
                oid = uuid.uuid4()
                p = products[(i + back) % PRODUCTS]
                orders.append(dict(id=oid, tenant_id=tid, order_number=f"H{i:03d}-{back:03d}", customer_id=c.id,
                                   customer_location_id=loc.id, status="DELIVERED", payment_status="PAID",
                                   payment_method="CASH", order_business_date=d - timedelta(days=1),
                                   production_date=d - timedelta(days=1), delivery_date=d, pricing_version="hist",
                                   subtotal_amount=amount, total_amount=amount, source="CUSTOMER_LINK",
                                   created_at=ts, updated_at=ts))
                items.append(dict(tenant_id=tid, order_id=oid, product_id=p.id, product_sku_snapshot=p.sku,
                                  product_name_ru_snapshot=p.name_ru, product_name_kk_snapshot=p.name_kk,
                                  unit_snapshot="PIECE", ordered_qty=Decimal(UNITS_PER_ORDER),
                                  unit_price=Decimal("200.00"), line_total=amount, price_source="BASE_PRICE",
                                  cost_price_snapshot=Decimal("100.00")))
                seq += 1
                bal += amount
                ledger.append(dict(tenant_id=tid, customer_id=c.id, entry_seq=seq, operation_type="DELIVERY_CHARGE",
                                   amount_signed=amount, balance_after=bal, effective_date=d,
                                   due_date=d + timedelta(days=7), order_id=oid, reason="hist", created_at=ts))
                if back % 7 == 0 and back > 7:
                    seq += 1
                    ledger.append(dict(tenant_id=tid, customer_id=c.id, entry_seq=seq, operation_type="PAYMENT",
                                       amount_signed=-bal, balance_after=Decimal("0"), effective_date=d,
                                       due_date=None, order_id=None, reason="hist", created_at=ts))
                    bal = Decimal("0")
            await db.execute(insert(Order), orders)
            await db.execute(insert(OrderItem), items)
            await db.execute(insert(FinancialLedgerEntry), ledger)
            n_orders += len(orders)
            n_ledger += len(ledger)
        await db.commit()

        specs = []
        for c, loc in zip(customers, locs, strict=True):
            link = await issue_customer_access_link(db, tenant_id=tid, customer_id=c.id, expires_in_days=7,
                                                    actor_user_id=owner.id, actor_role=Role.OWNER.value)
            specs.append({"location_id": str(loc.id), "token": link.raw_token})
        return {"tenant_id": tid, "products": [str(p.id) for p in products], "buyers": specs, "drivers": drivers,
                "history_orders": n_orders, "history_ledger": n_ledger}


async def staff(email: str, slug: str) -> tuple[httpx.AsyncClient, dict]:
    c = httpx.AsyncClient(base_url=BASE, timeout=120)
    r = await c.post("/v1/auth/login", json={"tenant_slug": slug, "email": email, "password": PWD})
    r.raise_for_status()
    return c, {"X-CSRF-Token": r.json()["csrf_token"]}


async def run_load_test() -> dict:
    slug = f"load-{uuid.uuid4().hex[:8]}"
    delivery_date = (date.today() + timedelta(days=3)).isoformat()
    t0 = time.perf_counter()
    s = await seed(slug)
    seed_s = time.perf_counter() - t0
    m = Metrics()
    created: list[str] = []

    async def buyer(i: int, spec: dict) -> None:
        async with httpx.AsyncClient(base_url=BASE, timeout=120) as c:
            sess = await m.call(c, "customer_session", "POST", "/v1/customer/session", json={"token": spec["token"]})
            if not sess:
                return
            h = {"X-CSRF-Token": sess["csrf_token"]}
            await m.call(c, "catalog", "GET", "/v1/customer/catalog")
            items = [{"product_id": s["products"][(i + k) % PRODUCTS], "qty": "25"} for k in range(4)]
            q = await m.call(c, "quote", "POST", "/v1/customer/quotes", headers=h, json={"items": items})
            if not q:
                return
            body = {"quote_id": q["id"], "customer_location_id": spec["location_id"], "delivery_date": delivery_date,
                    "payment_method": "CASH", "items": items}
            hk = {**h, "Idempotency-Key": f"{slug}-{i}"}
            o1 = await m.call(c, "order_create", "POST", "/v1/customer/orders", headers=hk, json=body)
            if not o1:
                return
            created.append(o1["id"])
            o2 = await m.call(c, "order_replay", "POST", "/v1/customer/orders", headers=hk, json=body)
            if o2 and o2["id"] != o1["id"]:
                m.errors.append("idempotency replay created a new order")

    t1 = time.perf_counter()
    for start in range(0, CUSTOMERS, BUYERS):
        await asyncio.gather(*(buyer(start + j, sp) for j, sp in enumerate(s["buyers"][start:start + BUYERS])))
    burst_s = time.perf_counter() - t1

    admin, ah = await staff(f"owner@{slug}.kz", slug)
    sem = asyncio.Semaphore(20)

    async def confirm(oid: str) -> None:
        async with sem:
            await m.call(admin, "order_confirm", "POST", f"/v1/admin/orders/{oid}/transition", headers=ah,
                         json={"to_status": "CONFIRMED"})

    await asyncio.gather(*(confirm(o) for o in created))
    plan = await m.call(admin, "plan_generate", "POST", "/v1/admin/production/plans/generate", headers=ah,
                        json={"delivery_date": delivery_date})
    units = 0
    if plan:
        for it in plan["items"]:
            units += int(Decimal(it["ordered_qty"]))
            await m.call(admin, "batch", "POST", f"/v1/admin/production/plans/{plan['id']}/batches", headers=ah,
                         json={"product_id": it["product_id"], "produced_qty": it["planned_qty"]})
        await m.call(admin, "plan_complete", "POST", f"/v1/admin/production/plans/{plan['id']}/complete", headers=ah)

    async def drive(k: int, did: str, email: str) -> None:
        chunk = created[k::DRIVERS]
        disp = await m.call(admin, "dispatch_create", "POST", "/v1/admin/dispatches", headers=ah,
                            json={"delivery_date": delivery_date, "driver_id": did, "order_ids": chunk})
        if not disp:
            return
        dc, dh = await staff(email, slug)
        for o in disp["orders"]:
            await m.call(dc, "delivery_confirm", "POST", "/v1/driver/deliveries",
                         headers={**dh, "Idempotency-Key": f"d-{o['order_id']}"},
                         json={"dispatch_id": disp["id"], "order_id": o["order_id"], "status": "DELIVERED_FULL"})
            await m.call(dc, "cash_collect", "POST", "/v1/admin/cash-collections",
                         headers={**dh, "Idempotency-Key": f"c-{o['order_id']}"},
                         json={"dispatch_id": disp["id"], "customer_id": o["customer_id"],
                               "order_id": o["order_id"], "amount": "10000"})
        await dc.aclose()

    t2 = time.perf_counter()
    await asyncio.gather(*(drive(k, did, em) for k, (did, em) in enumerate(s["drivers"])))
    drive_s = time.perf_counter() - t2

    pays = await m.call(admin, "payments_list", "GET", "/v1/admin/payments?status=PENDING&limit=500") or []

    async def pay(p: dict) -> None:
        async with sem:
            await m.call(admin, "payment_confirm", "POST", f"/v1/admin/payments/{p['id']}/confirm", headers=ah)

    await asyncio.gather(*(pay(p) for p in pays))
    await asyncio.gather(*(m.call(admin, "dashboard", "GET", "/v1/admin/dashboard") for _ in range(4)),
                         *(m.call(admin, "ar_aging", "GET", "/v1/admin/debts/aging") for _ in range(4)))
    await m.call(admin, "orders_list", "GET", "/v1/admin/orders?limit=100")
    year_ago = (date.today() - timedelta(days=HISTORY_DAYS)).isoformat()
    await m.call(admin, "report_year_orders", "GET", f"/v1/admin/reports/order_history?date_from={year_ago}")
    await admin.aclose()

    tid = s["tenant_id"]
    async with get_session_factory()() as db:
        new_orders = (await db.execute(select(func.count(Order.id)).where(
            Order.tenant_id == tid, Order.delivery_date == date.fromisoformat(delivery_date)))).scalar_one()
        delivered = (await db.execute(select(func.count(Order.id)).where(
            Order.tenant_id == tid, Order.delivery_date == date.fromisoformat(delivery_date),
            Order.status == "DELIVERED"))).scalar_one()
        rows = (await db.execute(select(FinancialLedgerEntry.customer_id, func.sum(FinancialLedgerEntry.amount_signed))
                                 .where(FinancialLedgerEntry.tenant_id == tid)
                                 .group_by(FinancialLedgerEntry.customer_id))).all()
        tails = dict((await db.execute(
            select(FinancialLedgerEntry.customer_id, FinancialLedgerEntry.balance_after)
            .where(FinancialLedgerEntry.tenant_id == tid)
            .distinct(FinancialLedgerEntry.customer_id)
            .order_by(FinancialLedgerEntry.customer_id, FinancialLedgerEntry.entry_seq.desc()))).all())
    mismatches = sum(1 for cid, total in rows if Decimal(total) != Decimal(tails[cid]))
    await close_db()
    total_req = sum(len(v) for v in m.lat.values())
    return {
        "profile": {"customers": CUSTOMERS, "products": PRODUCTS, "drivers": DRIVERS, "concurrent_buyers": BUYERS,
                    "history_days": HISTORY_DAYS, "history_orders": s["history_orders"],
                    "history_ledger_entries": s["history_ledger"], "units_for_day": units},
        "server": "uvicorn 2 workers",
        "seed_seconds": round(seed_s, 1),
        "buyer_burst_seconds": round(burst_s, 2),
        "driver_phase_seconds": round(drive_s, 2),
        "total_requests": total_req,
        "error_count": len(m.errors),
        "errors_sample": m.errors[:10],
        "latency_ms": {k: stats(v) for k, v in m.lat.items()},
        "integrity": {"expected_orders": CUSTOMERS, "created_orders": new_orders, "delivered_orders": delivered,
                      "confirmed_payments": len(pays), "ledger_tail_mismatches": mismatches},
    }


def main() -> None:
    guard()
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT),
         "--workers", "2", "--no-proxy-headers", "--log-level", "warning"],
        env={**os.environ, "LOG_LEVEL": "WARNING"},
    )
    try:
        for _ in range(120):
            try:
                if httpx.get(f"{BASE}/health/ready").status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        res = asyncio.run(run_load_test())
    finally:
        server.terminate()
        server.wait(timeout=30)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    integ = res["integrity"]
    ok = (res["error_count"] == 0 and integ["created_orders"] == CUSTOMERS and integ["delivered_orders"] == CUSTOMERS
          and integ["confirmed_payments"] == CUSTOMERS and integ["ledger_tail_mismatches"] == 0
          and res["profile"]["units_for_day"] == CUSTOMERS * UNITS_PER_ORDER)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
