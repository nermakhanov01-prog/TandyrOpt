from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import openpyxl
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.reports.service import REPORT_CODES
from app.domains.tenants.models import Tenant, TenantSettings
from app.main import create_app


async def _setup_tenant() -> dict:
    factory = get_session_factory()
    slug = f"stage10-{uuid.uuid4().hex[:8]}"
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
async def test_owner_dashboard_all_10_reports_exports_staff_and_audit(
    api_client: AsyncClient,
) -> None:
    ctx = await _setup_tenant()
    csrf = (
        await api_client.post(
            "/v1/auth/login",
            json={"email": ctx["email"], "password": ctx["pwd"], "tenant_slug": ctx["slug"]},
        )
    ).json()["csrf_token"]

    # Create sample data: category, product (with cost_price=100), customer, driver, order, production, delivery, payment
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
                "sku": "RPT-S10",
                "name_ru": "Лепешка Отчётная",
                "name_kk": "Нан",
                "unit": "PIECE",
                "qty_precision": 0,
                "base_price": "200.00",
                "cost_price": "110.00",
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
                "shop_name": "Магазин Аналитика",
                "contact_person": "Данияр",
                "phone": "+77012223344",
                "locations": [{"label": "Т1", "address": "ул. Абая 10"}],
            },
        )
    ).json()
    drv = (
        await api_client.post(
            "/v1/admin/drivers",
            headers={"X-CSRF-Token": csrf},
            json={"full_name": "Водитель Отчёт", "phone": "+77012223355"},
        )
    ).json()

    today = datetime.now(UTC).date()
    dd = today.isoformat()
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
                "items": [{"product_id": prod["id"], "qty": "30"}],  # 6000 KZT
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
        json={"product_id": prod["id"], "produced_qty": "30", "defect_qty": "0"},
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
    await api_client.post(
        "/v1/driver/deliveries",
        headers={"X-CSRF-Token": csrf},
        json={"dispatch_id": disp["id"], "order_id": order["id"], "status": "DELIVERED_FULL"},
    )
    await api_client.post(
        "/v1/admin/payments",
        headers={"X-CSRF-Token": csrf},
        json={
            "customer_id": cust["id"],
            "method": "CASH",
            "amount": "2500.00",
            "payment_date": dd,
            "auto_confirm": True,
        },
    )

    # 1. Verify Owner Dashboard strictly matches Ledger ground truth
    dash = (await api_client.get(f"/v1/admin/dashboard?target_date={dd}")).json()
    assert Decimal(dash["ordered_value"]) == Decimal("6000.00")
    assert Decimal(dash["delivered_value"]) == Decimal("6000.00")
    assert Decimal(dash["collected_payments"]) == Decimal("2500.00")
    assert Decimal(dash["total_ar"]) == Decimal("3500.00")

    # 2. Verify ALL 10 reports return valid structured rows
    catalog = (await api_client.get("/v1/admin/reports")).json()
    assert len(catalog) == 10
    d_from = (today - timedelta(days=5)).isoformat()
    d_to = (today + timedelta(days=1)).isoformat()
    for code in REPORT_CODES:
        r = await api_client.get(f"/v1/admin/reports/{code}?date_from={d_from}&date_to={d_to}")
        assert r.status_code == 200, f"Report {code} failed: {r.text}"
        body = r.json()
        assert body["report_code"] == code
        assert isinstance(body["columns"], list) and len(body["columns"]) > 0

    # Verify Products gross margin (6000 - 30*110 = 2700.00)
    prod_rpt = (await api_client.get(f"/v1/admin/reports/products?date_from={d_from}&date_to={d_to}")).json()
    assert prod_rpt["rows"][0]["estimated_gross_margin"] == "2700.00"

    # 3. Verify real XLSX, PDF, and CSV exports
    xlsx = await api_client.get(f"/v1/admin/reports/reconciliation_act/export/xlsx?date_from={d_from}&date_to={d_to}")
    assert xlsx.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xlsx.content))
    assert wb.active.max_row >= 3  # header + delivery_charge + payment

    pdf = await api_client.get(f"/v1/admin/reports/debt_aging/export/pdf?date_from={d_from}&date_to={d_to}")
    assert pdf.status_code == 200
    assert pdf.content[:5] == b"%PDF-"

    csv_resp = await api_client.get(f"/v1/admin/reports/payments/export/csv?date_from={d_from}&date_to={d_to}")
    assert csv_resp.status_code == 200
    assert "2500.00" in csv_resp.text

    # 4. Staff creation & listing + Audit log
    st = await api_client.post(
        "/v1/admin/staff",
        headers={"X-CSRF-Token": csrf},
        json={
            "email": f"accountant-{ctx['slug']}@test.kz",
            "full_name": "Бухгалтер Айнур",
            "password": "StrongPassword123!",
            "role": "ACCOUNTANT",
        },
    )
    assert st.status_code == 201
    staff_list = (await api_client.get("/v1/admin/staff")).json()
    assert len(staff_list) == 2

    audit_rows = (await api_client.get("/v1/admin/audit")).json()
    assert len(audit_rows) >= 4
