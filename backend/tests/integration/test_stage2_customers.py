from __future__ import annotations

import io
import os
import uuid
from datetime import time

import openpyxl
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.customers.models import Customer, CustomerAccessToken
from app.domains.tenants.models import Tenant, TenantSettings
from app.main import create_app


@pytest_asyncio.fixture
async def api_client():
    os.environ["ENVIRONMENT"] = "test"
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    await close_db()


async def _setup_tenant(slug_prefix: str) -> dict:
    sf = get_session_factory()
    uid = uuid.uuid4().hex[:8]
    async with sf() as db:
        tenant = Tenant(slug=f"{slug_prefix}-{uid}", name=f"Bakery {slug_prefix} {uid}")
        db.add(tenant)
        await db.flush()
        db.add(TenantSettings(tenant_id=tenant.id, timezone="Asia/Almaty", order_cutoff_time=time(21, 0)))
        email = f"owner.{uid}@{slug_prefix}.kz"
        pwd = "OwnerPassword123!"
        user = User(email=email, full_name="Owner", password_hash=hash_password(pwd), is_active=True)
        db.add(user)
        await db.flush()
        db.add(TenantMembership(tenant_id=tenant.id, user_id=user.id, role=Role.OWNER.value))
        await db.commit()
        return {"tenant_id": tenant.id, "tenant_slug": tenant.slug, "email": email, "pwd": pwd}


async def _login(client: AsyncClient, ctx: dict) -> str:
    resp = await client.post(
        "/v1/auth/login",
        json={"email": ctx["email"], "password": ctx["pwd"], "tenant_slug": ctx["tenant_slug"]},
    )
    assert resp.status_code == 200
    return resp.json()["csrf_token"]


@pytest.mark.asyncio
async def test_customer_multi_location_personal_link_revocation_and_step_up(
    api_client: AsyncClient,
) -> None:
    ctx = await _setup_tenant("custflow")
    csrf = await _login(api_client, ctx)

    # Create customer with 2 retail locations and step-up PIN
    create_resp = await api_client.post(
        "/v1/admin/customers",
        headers={"X-CSRF-Token": csrf},
        json={
            "shop_name": "Магазин Алатау",
            "contact_person": "Серик",
            "phone": "+77013334455",
            "payment_type": "MIXED",
            "payment_term_days": 7,
            "step_up_pin": "4829",
            "credit_settings": {
                "credit_limit": "250000.00",
                "payment_term_days": 7,
                "credit_policy": "REQUIRE_MANAGER_APPROVAL",
            },
            "locations": [
                {"label": "Точка 1", "address": "ул. Абая 10", "district": "Алмалинский", "is_primary": True},
                {"label": "Точка 2", "address": "ул. Толе би 55", "district": "Алмалинский", "is_primary": False},
            ],
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    customer = create_resp.json()
    assert len(customer["locations"]) == 2
    assert "balance" not in customer
    assert not hasattr(Customer, "balance")
    assert customer["has_step_up_pin"] is True
    customer_id = customer["id"]

    # Add 3rd location
    loc3 = await api_client.post(
        f"/v1/admin/customers/{customer_id}/locations",
        headers={"X-CSRF-Token": csrf},
        json={"label": "Точка 3", "address": "пр. Достык 100", "district": "Медеуский"},
    )
    assert loc3.status_code == 201

    # Issue personal access link
    link_resp = await api_client.post(
        f"/v1/admin/customers/{customer_id}/access-link",
        headers={"X-CSRF-Token": csrf},
        json={"expires_in_days": 30},
    )
    assert link_resp.status_code == 201
    link_data = link_resp.json()
    raw_token_1 = link_data["raw_token"]
    assert len(raw_token_1) >= 32
    assert customer_id not in link_data["personal_url"]
    assert "Алатау" not in link_data["personal_url"]

    # Verify DB stores ONLY hash, never raw token
    sf = get_session_factory()
    async with sf() as db:
        tok_row = (
            await db.execute(
                select(CustomerAccessToken).where(CustomerAccessToken.id == uuid.UUID(link_data["token_id"]))
            )
        ).scalar_one()
        assert tok_row.token_hash != raw_token_1
        assert len(tok_row.token_hash) == 64

    # Use a fresh customer client (no staff cookies)
    app = api_client._transport.app  # type: ignore[attr-defined]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as cust_client:
        exch = await cust_client.post("/v1/customer/session", json={"token": raw_token_1})
        assert exch.status_code == 200
        assert exch.headers.get("referrer-policy") == "no-referrer"
        assert "noindex" in (exch.headers.get("x-robots-tag") or "")
        assert exch.headers.get("cache-control") == "no-store"
        cust_csrf = exch.json()["csrf_token"]
        assert len(exch.json()["locations"]) == 3

        # Customer cannot access staff admin endpoints
        assert (await cust_client.get("/v1/admin/customers")).status_code == 401

        # Financial access requires step-up PIN
        assert (await cust_client.get("/v1/customer/financial-access-check")).status_code == 403

        # Wrong PIN rejected
        bad_pin = await cust_client.post(
            "/v1/customer/step-up",
            headers={"X-CSRF-Token": cust_csrf},
            json={"pin": "0000"},
        )
        assert bad_pin.status_code == 401

        # Correct PIN unlocks financial access check
        ok_pin = await cust_client.post(
            "/v1/customer/step-up",
            headers={"X-CSRF-Token": cust_csrf},
            json={"pin": "4829"},
        )
        assert ok_pin.status_code == 200
        assert (await cust_client.get("/v1/customer/financial-access-check")).status_code == 200

        # Admin reissues personal link -> old session & old raw token immediately invalidated!
        reissue = await api_client.post(
            f"/v1/admin/customers/{customer_id}/access-link",
            headers={"X-CSRF-Token": csrf},
            json={},
        )
        assert reissue.status_code == 201
        raw_token_2 = reissue.json()["raw_token"]
        assert raw_token_2 != raw_token_1

        assert (await cust_client.get("/v1/customer/me")).status_code == 401
        assert (await cust_client.post("/v1/customer/session", json={"token": raw_token_1})).status_code == 401

        # New token works
        exch2 = await cust_client.post("/v1/customer/session", json={"token": raw_token_2})
        assert exch2.status_code == 200

        # Explicit revoke immediately invalidates new token too
        rev = await api_client.post(
            f"/v1/admin/customers/{customer_id}/access-link/revoke?reason=lost_phone",
            headers={"X-CSRF-Token": csrf},
        )
        assert rev.status_code == 200
        assert rev.json()["revoked_count"] == 1
        assert (await cust_client.get("/v1/customer/me")).status_code == 401


@pytest.mark.asyncio
async def test_csv_and_xlsx_import_preview_duplicates_and_commit(api_client: AsyncClient) -> None:
    ctx = await _setup_tenant("importtest")
    csrf = await _login(api_client, ctx)

    # Pre-create one existing customer
    r0 = await api_client.post(
        "/v1/admin/customers",
        headers={"X-CSRF-Token": csrf},
        json={
            "shop_name": "Существующий Магазин",
            "contact_person": "Иван",
            "phone": "+77019990001",
            "locations": [{"label": "Осн", "address": "ул. Мира 1"}],
        },
    )
    assert r0.status_code == 201

    csv_content = (
        "shop_name;contact_person;phone;address;district;payment_type;payment_term_days;credit_limit\n"
        "Новый Магазин 1;Алия;+77019990002;ул. Гоголя 12;Алмалинский;MIXED;7;100000\n"
        "Существующий Магазин;Иван;87019990001;ул. Мира 1;Центр;CASH;0;0\n"
        "Дубликат В Файле;Алия;+77019990002;ул. Гоголя 12;Алмалинский;CASH;0;0\n"
        "Битая Строка;Без телефона;123;ул. Ошибки 1;Центр;CASH;0;0\n"
    ).encode("utf-8")

    prev = await api_client.post(
        "/v1/admin/customers/import/preview",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("shops.csv", csv_content, "text/csv")},
    )
    assert prev.status_code == 200, prev.text
    preview = prev.json()
    assert preview["total_rows"] == 4
    assert preview["valid_rows"] == 1
    assert preview["duplicate_rows"] == 2
    assert preview["error_rows"] == 1

    # Commit preview skipping duplicates
    commit = await api_client.post(
        "/v1/admin/customers/import/commit",
        headers={"X-CSRF-Token": csrf},
        json={"rows": preview["rows"], "skip_duplicates": True},
    )
    assert commit.status_code == 201
    assert commit.json()["created_count"] == 1
    assert commit.json()["skipped_count"] == 3

    # Verify XLSX preview works too
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Название магазина", "Контактное лицо", "Телефон", "Адрес доставки", "Кредитный лимит"])
    ws.append(["Магазин из Excel", "Данияр", "+77051112233", "пр. Сейфуллина 45", 50000])
    buf = io.BytesIO()
    wb.save(buf)
    xlsx_prev = await api_client.post(
        "/v1/admin/customers/import/preview",
        headers={"X-CSRF-Token": csrf},
        files={
            "file": (
                "shops.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert xlsx_prev.status_code == 200
    assert xlsx_prev.json()["valid_rows"] == 1


@pytest.mark.asyncio
async def test_customer_tenant_isolation_and_bruteforce_rate_limit(api_client: AsyncClient) -> None:
    tenant_a = await _setup_tenant("iso-a")
    tenant_b = await _setup_tenant("iso-b")

    csrf_a = await _login(api_client, tenant_a)
    c_a = (
        await api_client.post(
            "/v1/admin/customers",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "shop_name": "Секретный Магазин А",
                "contact_person": "Асан",
                "phone": "+77014445566",
                "locations": [{"label": "Т1", "address": "ул. А 1"}],
            },
        )
    ).json()

    # Tenant B cannot read, patch, or issue link for Tenant A's customer
    csrf_b = await _login(api_client, tenant_b)
    assert (await api_client.get(f"/v1/admin/customers/{c_a['id']}")).status_code == 404
    assert (
        await api_client.post(
            f"/v1/admin/customers/{c_a['id']}/access-link",
            headers={"X-CSRF-Token": csrf_b},
            json={},
        )
    ).status_code == 404

    # Brute-force rate limit on /v1/customer/session (limit = 10/min)
    got_429 = False
    for i in range(15):
        r = await api_client.post(
            "/v1/customer/session",
            headers={"x-test-rate-limit": "1"},
            json={"token": f"invalid_guess_token_attempt_{i:02d}_padding"},
        )
        if r.status_code == 429:
            got_429 = True
            break
    assert got_429 is True


@pytest.mark.asyncio
async def test_hardening_dual_csrf_corrupt_xlsx_phone_validation_and_logout_csrf(
    api_client: AsyncClient,
) -> None:
    ctx = await _setup_tenant("harden")
    staff_csrf = await _login(api_client, ctx)

    # Create customer & issue personal link
    c = (
        await api_client.post(
            "/v1/admin/customers",
            headers={"X-CSRF-Token": staff_csrf},
            json={
                "shop_name": "Магазин Проверка",
                "contact_person": "Марат",
                "phone": "+77017778899",
                "payment_term_days": 5,
                "locations": [{"label": "Т1", "address": "ул. Абая 5"}],
            },
        )
    ).json()
    cid = c["id"]

    # Invalid phone update rejected (422)
    bad_phone = await api_client.patch(
        f"/v1/admin/customers/{cid}",
        headers={"X-CSRF-Token": staff_csrf},
        json={"phone": "123"},
    )
    assert bad_phone.status_code == 422

    # payment_term_days stays synced with credit_settings
    upd = await api_client.patch(
        f"/v1/admin/customers/{cid}",
        headers={"X-CSRF-Token": staff_csrf},
        json={"payment_term_days": 14},
    )
    assert upd.status_code == 200
    assert upd.json()["payment_term_days"] == 14
    assert upd.json()["credit_settings"]["payment_term_days"] == 14

    # Corrupt .xlsx upload returns clean 422 (never 500)
    corrupt = await api_client.post(
        "/v1/admin/customers/import/preview",
        headers={"X-CSRF-Token": staff_csrf},
        files={
            "file": (
                "broken.xlsx",
                b"this-is-not-a-valid-zip-or-xlsx-file",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert corrupt.status_code == 422

    # Dual session in SAME browser (staff + customer) MUST NOT collide on CSRF cookies!
    link = (
        await api_client.post(
            f"/v1/admin/customers/{cid}/access-link",
            headers={"X-CSRF-Token": staff_csrf},
            json={},
        )
    ).json()
    exch = await api_client.post("/v1/customer/session", json={"token": link["raw_token"]})
    assert exch.status_code == 200
    # Staff CSRF mutation still succeeds even after customer session cookie was set in same client!
    still_ok = await api_client.patch(
        f"/v1/admin/customers/{cid}",
        headers={"X-CSRF-Token": staff_csrf},
        json={"comment": "Dual cookie test passed"},
    )
    assert still_ok.status_code == 200

    # Logout without CSRF token fails with 403
    no_csrf_logout = await api_client.post("/v1/auth/logout")
    assert no_csrf_logout.status_code == 403
    ok_logout = await api_client.post("/v1/auth/logout", headers={"X-CSRF-Token": staff_csrf})
    assert ok_logout.status_code == 200

