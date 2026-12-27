"""Stage 12: Real Concurrent Load Test (50 concurrent buyers + idempotency + ledger integrity)."""
from __future__ import annotations

import asyncio
import json
import math
import statistics
import time
import uuid
from datetime import date, time as dt_time, timedelta
from decimal import Decimal

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.customers.models import Customer, CustomerLocation
from app.domains.customers.service import issue_customer_access_link
from app.domains.finance.models import FinancialLedgerEntry, LedgerOperationType
from app.domains.finance.service import post_ledger_entry
from app.domains.orders.models import Order
from app.domains.products.models import Product, ProductCategory, ProductUnit
from app.domains.tenants.models import Tenant, TenantSettings
from app.main import create_app


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, math.ceil((p / 100.0) * len(s)) - 1))
    return round(s[idx], 2)


async def run_load_test(num_buyers: int = 50) -> dict:
    app = create_app()
    slug = f"load-{uuid.uuid4().hex[:8]}"
    owner_email = f"owner@{slug}.kz"
    owner_pwd = "LoadOwner123!"
    delivery_date = (date.today() + timedelta(days=3)).isoformat()

    # 1. Seed high-volume tenant (50 shops, 10 products, 200 ledger entries)
    t_seed_start = time.perf_counter()
    buyer_specs: list[dict] = []
    async with get_session_factory()() as db:
        tenant = Tenant(name=f"Load Bakery {slug}", slug=slug, default_currency="KZT", is_active=True)
        db.add(tenant)
        await db.flush()
        db.add(TenantSettings(tenant_id=tenant.id, order_cutoff_time=dt_time(23, 59)))

        owner = User(email=owner_email, full_name="Load Owner", password_hash=hash_password(owner_pwd), is_active=True)
        db.add(owner)
        await db.flush()
        db.add(TenantMembership(tenant_id=tenant.id, user_id=owner.id, role=Role.OWNER.value))

        cat = ProductCategory(tenant_id=tenant.id, slug="bread", name_ru="Хлеб", name_kk="Нан")
        db.add(cat)
        await db.flush()

        products: list[Product] = []
        for idx in range(10):
            p = Product(
                tenant_id=tenant.id,
                category_id=cat.id,
                sku=f"LOAD-{idx:02d}",
                name_ru=f"Лепёшка #{idx}",
                name_kk=f"Нан #{idx}",
                unit=ProductUnit.PIECE.value,
                base_price=Decimal("200.00") + Decimal(idx * 25),
                cost_price=Decimal("100.00"),
                min_order_qty=Decimal("1"),
                qty_step=Decimal("1"),
                is_active=True,
            )
            db.add(p)
            products.append(p)
        await db.flush()
        p_ids = [str(p.id) for p in products]

        customers: list[tuple[Customer, CustomerLocation]] = []
        for i in range(num_buyers):
            c = Customer(
                tenant_id=tenant.id,
                shop_name=f"Магазин Нагрузки #{i+1:02d}",
                contact_person=f"Buyer {i+1}",
                phone=f"+7701{i:07d}",
                phone_normalized=f"+7701{i:07d}",
                is_active=True,
            )
            db.add(c)
            await db.flush()
            loc = CustomerLocation(
                tenant_id=tenant.id,
                customer_id=c.id,
                label="Main",
                address=f"Алматы, ул. Абая {i+1}",
                is_primary=True,
                is_active=True,
            )
            db.add(loc)
            await db.flush()
            customers.append((c, loc))

            # Seed 4 historical ledger entries per shop (200 total)
            for j in range(2):
                await post_ledger_entry(
                    db,
                    tenant_id=tenant.id,
                    customer_id=c.id,
                    operation_type=LedgerOperationType.DELIVERY_CHARGE,
                    amount_signed=Decimal("5000.00"),
                    effective_date=date.today() - timedelta(days=20 - j * 5),
                    due_date=date.today() - timedelta(days=13 - j * 5),
                    reason=f"Hist charge {j}",
                    created_by_user_id=owner.id,
                )
                await post_ledger_entry(
                    db,
                    tenant_id=tenant.id,
                    customer_id=c.id,
                    operation_type=LedgerOperationType.PAYMENT,
                    amount_signed=Decimal("-3000.00"),
                    effective_date=date.today() - timedelta(days=18 - j * 5),
                    reason=f"Hist payment {j}",
                    created_by_user_id=owner.id,
                )
        await db.commit()
        tenant_id = tenant.id
        owner_id = owner.id

        for c, loc in customers:
            link = await issue_customer_access_link(
                db,
                tenant_id=tenant_id,
                customer_id=c.id,
                expires_in_days=7,
                actor_user_id=owner_id,
                actor_role=Role.OWNER.value,
            )
            buyer_specs.append({
                "customer_id": str(c.id),
                "location_id": str(loc.id),
                "token": link.raw_token,
            })

    seed_elapsed_s = round(time.perf_counter() - t_seed_start, 2)

    # 2. Fire 50 concurrent buyer workflows (session -> quote -> order -> duplicate idempotent replay)
    quote_latencies_ms: list[float] = []
    order_latencies_ms: list[float] = []
    replay_latencies_ms: list[float] = []
    errors: list[str] = []

    async def _buyer_flow(idx: int, spec: dict) -> None:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://loadtest") as client:
            r_sess = await client.post("/v1/customer/session", json={"token": spec["token"]})
            if r_sess.status_code != 200:
                errors.append(f"buyer {idx} session {r_sess.status_code}: {r_sess.text}")
                return
            csrf = client.cookies.get("tandyr_cust_csrf") or ""

            items = [
                {"product_id": p_ids[idx % len(p_ids)], "qty": "10"},
                {"product_id": p_ids[(idx + 1) % len(p_ids)], "qty": "5"},
            ]

            t0 = time.perf_counter()
            r_q = await client.post("/v1/customer/quotes", headers={"X-CSRF-Token": csrf}, json={"items": items})
            quote_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            if r_q.status_code != 200:
                errors.append(f"buyer {idx} quote {r_q.status_code}: {r_q.text}")
                return
            quote_id = r_q.json()["id"]

            idem_key = f"load-order-{slug}-{idx}"
            order_payload = {
                "quote_id": quote_id,
                "customer_location_id": spec["location_id"],
                "delivery_date": delivery_date,
                "payment_method": "CASH",
                "items": items,
            }

            t1 = time.perf_counter()
            r_o1 = await client.post(
                "/v1/customer/orders",
                headers={"X-CSRF-Token": csrf, "Idempotency-Key": idem_key},
                json=order_payload,
            )
            order_latencies_ms.append((time.perf_counter() - t1) * 1000.0)
            if r_o1.status_code != 201:
                errors.append(f"buyer {idx} order1 {r_o1.status_code}: {r_o1.text}")
                return

            # Immediate duplicate submission with identical Idempotency-Key
            t2 = time.perf_counter()
            r_o2 = await client.post(
                "/v1/customer/orders",
                headers={"X-CSRF-Token": csrf, "Idempotency-Key": idem_key},
                json=order_payload,
            )
            replay_latencies_ms.append((time.perf_counter() - t2) * 1000.0)
            if r_o2.status_code not in (200, 201) or r_o2.json()["id"] != r_o1.json()["id"]:
                errors.append(f"buyer {idx} replay mismatch: {r_o2.status_code}")

    t_burst_start = time.perf_counter()
    await asyncio.gather(*(_buyer_flow(i, spec) for i, spec in enumerate(buyer_specs)))
    burst_elapsed_s = time.perf_counter() - t_burst_start

    # 3. Concurrent Admin Dashboard & AR Aging queries (20 parallel reads)
    admin_latencies_ms: list[float] = []
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://loadtest") as admin_client:
        r_login = await admin_client.post(
            "/v1/auth/login",
            json={"tenant_slug": slug, "email": owner_email, "password": owner_pwd},
        )
        assert r_login.status_code == 200, r_login.text

        async def _admin_read(path: str) -> None:
            t0 = time.perf_counter()
            r = await admin_client.get(path)
            admin_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            if r.status_code != 200:
                errors.append(f"admin {path} {r.status_code}")

        await asyncio.gather(
            *(_admin_read("/v1/admin/dashboard") for _ in range(10)),
            *(_admin_read("/v1/admin/debts/aging") for _ in range(10)),
        )

    # 4. Strict DB Integrity Verification
    async with get_session_factory()() as db:
        orders_count = (
            await db.execute(select(func.count(Order.id)).where(Order.tenant_id == tenant_id))
        ).scalar_one()
        ledger_rows = (
            await db.execute(
                select(
                    FinancialLedgerEntry.customer_id,
                    func.sum(FinancialLedgerEntry.amount_signed),
                )
                .where(FinancialLedgerEntry.tenant_id == tenant_id)
                .group_by(FinancialLedgerEntry.customer_id)
            )
        ).all()
        expected_balance = Decimal("4000.00")  # 2*(5000 - 3000)
        balance_mismatches = sum(1 for _, bal in ledger_rows if Decimal(str(bal)) != expected_balance)

    await close_db()

    total_buyer_requests = num_buyers * 4  # session + quote + order + replay
    result = {
        "concurrent_buyers": num_buyers,
        "seed_elapsed_seconds": seed_elapsed_s,
        "burst_elapsed_seconds": round(burst_elapsed_s, 3),
        "total_buyer_requests": total_buyer_requests,
        "buyer_throughput_rps": round(total_buyer_requests / max(burst_elapsed_s, 0.001), 2),
        "error_count": len(errors),
        "error_rate_pct": round((len(errors) / total_buyer_requests) * 100.0, 3),
        "errors_sample": errors[:5],
        "quote_latency_ms": {
            "p50": _percentile(quote_latencies_ms, 50),
            "p95": _percentile(quote_latencies_ms, 95),
            "p99": _percentile(quote_latencies_ms, 99),
            "mean": round(statistics.mean(quote_latencies_ms), 2) if quote_latencies_ms else 0.0,
        },
        "order_latency_ms": {
            "p50": _percentile(order_latencies_ms, 50),
            "p95": _percentile(order_latencies_ms, 95),
            "p99": _percentile(order_latencies_ms, 99),
            "mean": round(statistics.mean(order_latencies_ms), 2) if order_latencies_ms else 0.0,
        },
        "idempotent_replay_latency_ms": {
            "p50": _percentile(replay_latencies_ms, 50),
            "p95": _percentile(replay_latencies_ms, 95),
            "p99": _percentile(replay_latencies_ms, 99),
        },
        "admin_dashboard_and_ar_latency_ms": {
            "requests": len(admin_latencies_ms),
            "p50": _percentile(admin_latencies_ms, 50),
            "p95": _percentile(admin_latencies_ms, 95),
            "p99": _percentile(admin_latencies_ms, 99),
        },
        "db_integrity": {
            "expected_unique_orders": num_buyers,
            "actual_unique_orders": int(orders_count),
            "duplicate_orders": int(orders_count) - num_buyers,
            "ledger_customers_checked": len(ledger_rows),
            "ledger_balance_mismatches": balance_mismatches,
        },
    }
    return result


if __name__ == "__main__":
    res = asyncio.run(run_load_test(50))
    print(json.dumps(res, indent=2, ensure_ascii=False))
    assert res["error_count"] == 0, f"Load test errors: {res['errors_sample']}"
    assert res["db_integrity"]["duplicate_orders"] == 0
    assert res["db_integrity"]["ledger_balance_mismatches"] == 0
