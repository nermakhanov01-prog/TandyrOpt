from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime, timedelta

import openpyxl
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.tenants.models import Tenant, TenantSettings
from app.main import create_app


async def _setup_tenant_with_roles() -> dict:
    factory = get_session_factory()
    slug = f"stage4-{uuid.uuid4().hex[:8]}"
    async with factory() as db:
        tenant = Tenant(slug=slug, name=f"Bakery {slug}")
        db.add(tenant)
        await db.flush()
        db.add(TenantSettings(tenant_id=tenant.id, allow_operator_post_cutoff_edit=False))

        users = {}
        for role in (Role.OWNER, Role.OPERATOR):
            email = f"{role.value.lower()}-{slug}@test.kz"
            pwd = "Password123!"
            u = User(email=email, full_name=role.value, password_hash=hash_password(pwd))
            db.add(u)
            await db.flush()
            db.add(TenantMembership(tenant_id=tenant.id, user_id=u.id, role=role.value))
            users[role.value] = (email, pwd)

        await db.commit()
        return {"tenant_id": tenant.id, "tenant_slug": slug, "users": users}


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
async def test_admin_orders_manual_confirm_cancel_post_cutoff_missing_shops_and_exports(
    api_client: AsyncClient,
) -> None:
    ctx = await _setup_tenant_with_roles()
    owner_csrf = await _login(api_client, *ctx["users"]["OWNER"], ctx["tenant_slug"])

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
                "sku": "LEP-S4",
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

    c1 = (
        await api_client.post(
            "/v1/admin/customers",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "shop_name": "Магазин А",
                "contact_person": "Асан",
                "phone": "+77011112233",
                "locations": [{"label": "Т1", "address": "ул. Абая 1"}],
            },
        )
    ).json()
    c2 = (
        await api_client.post(
            "/v1/admin/customers",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "shop_name": "Магазин Б (без заказа)",
                "contact_person": "Усен",
                "phone": "+77011112244",
                "locations": [{"label": "Т2", "address": "ул. Абая 2"}],
            },
        )
    ).json()

    # Delivery date = today (already past yesterday's 21:00 cutoff -> post-cutoff edit tests!)
    today = datetime.now(UTC).date()
    future_date = today + timedelta(days=3)

    # 1. Create manual order for today (post-cutoff!) and one for future_date (pre-cutoff)
    ord_today = await api_client.post(
        "/v1/admin/orders",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "customer_id": c1["id"],
            "customer_location_id": c1["locations"][0]["id"],
            "delivery_date": today.isoformat(),
            "payment_method": "CASH",
            "auto_confirm": False,
            "items": [{"product_id": prod["id"], "qty": "20"}],
        },
    )
    assert ord_today.status_code == 201, ord_today.text
    order_id = ord_today.json()["id"]
    assert ord_today.json()["status"] == "SUBMITTED"

    # 2. Post-cutoff edit WITHOUT reason -> 422 REASON_REQUIRED
    no_reason = await api_client.patch(
        f"/v1/admin/orders/{order_id}",
        headers={"X-CSRF-Token": owner_csrf},
        json={"items": [{"product_id": prod["id"], "qty": "30"}]},
    )
    assert no_reason.status_code == 422
    assert no_reason.json()["code"] == "REASON_REQUIRED"

    # 3. Post-cutoff edit BY OWNER WITH reason -> 200 + revision 2 + is_post_cutoff_modified=True
    owner_edit = await api_client.patch(
        f"/v1/admin/orders/{order_id}",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "reason": "Дозаказ по звонку клиента",
            "items": [{"product_id": prod["id"], "qty": "30"}],
        },
    )
    assert owner_edit.status_code == 200, owner_edit.text
    assert owner_edit.json()["revision_number"] == 2
    assert owner_edit.json()["is_post_cutoff_modified"] is True
    assert len(owner_edit.json()["revisions"]) == 2

    # 4. Operator post-cutoff edit forbidden when allow_operator_post_cutoff_edit=False
    op_csrf = await _login(api_client, *ctx["users"]["OPERATOR"], ctx["tenant_slug"])
    op_edit = await api_client.patch(
        f"/v1/admin/orders/{order_id}",
        headers={"X-CSRF-Token": op_csrf},
        json={"reason": "Попытка оператора", "items": [{"product_id": prod["id"], "qty": "40"}]},
    )
    assert op_edit.status_code == 403
    assert op_edit.json()["code"] == "POST_CUTOFF_EDIT_FORBIDDEN"

    # 5. Confirm order + test missing-shops list
    owner_csrf = await _login(api_client, *ctx["users"]["OWNER"], ctx["tenant_slug"])
    conf = await api_client.post(
        f"/v1/admin/orders/{order_id}/transition",
        headers={"X-CSRF-Token": owner_csrf},
        json={"to_status": "CONFIRMED", "reason": "Одобрено"},
    )
    assert conf.status_code == 200
    assert conf.json()["status"] == "CONFIRMED"

    missing = (await api_client.get(f"/v1/admin/orders/missing-shops?delivery_date={today.isoformat()}")).json()
    missing_ids = {m["customer_id"] for m in missing}
    assert c2["id"] in missing_ids
    assert c1["id"] not in missing_ids

    # 6. Verify XLSX & PDF exports are real, valid binary documents
    xlsx_resp = await api_client.get(f"/v1/admin/orders/export/xlsx?delivery_date={today.isoformat()}")
    assert xlsx_resp.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_resp.content))
    ws = wb.active
    assert ws.max_row == 2  # header + 1 order

    pdf_resp = await api_client.get(f"/v1/admin/orders/export/pdf?delivery_date={today.isoformat()}")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content[:5] == b"%PDF-"

    # 7. Cancel a future order requires mandatory reason
    ord_fut = (
        await api_client.post(
            "/v1/admin/orders",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "customer_id": c2["id"],
                "customer_location_id": c2["locations"][0]["id"],
                "delivery_date": future_date.isoformat(),
                "payment_method": "CASH",
                "items": [{"product_id": prod["id"], "qty": "10"}],
            },
        )
    ).json()
    bad_cancel = await api_client.post(
        f"/v1/admin/orders/{ord_fut['id']}/transition",
        headers={"X-CSRF-Token": owner_csrf},
        json={"to_status": "CANCELLED"},
    )
    assert bad_cancel.status_code == 422

    ok_cancel = await api_client.post(
        f"/v1/admin/orders/{ord_fut['id']}/transition",
        headers={"X-CSRF-Token": owner_csrf},
        json={"to_status": "CANCELLED", "reason": "Магазин закрыт на ремонт"},
    )
    assert ok_cancel.status_code == 200
    assert ok_cancel.json()["status"] == "CANCELLED"
    assert ok_cancel.json()["cancellation_reason"] == "Магазин закрыт на ремонт"
