from __future__ import annotations

import os
import uuid
from datetime import time
from decimal import Decimal

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.audit.models import AuditLog
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.products.models import Product, ProductCategory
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


async def _create_tenant_with_users(slug_prefix: str) -> dict:
    sf = get_session_factory()
    uid = uuid.uuid4().hex[:8]
    async with sf() as db:
        tenant = Tenant(slug=f"{slug_prefix}-{uid}", name=f"Bakery {slug_prefix} {uid}")
        db.add(tenant)
        await db.flush()
        db.add(
            TenantSettings(
                tenant_id=tenant.id,
                timezone="Asia/Almaty",
                order_cutoff_time=time(21, 0, 0),
                default_locale="ru",
            )
        )
        users: dict[str, tuple[str, str]] = {}
        for role in (Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.BAKER, Role.DRIVER, Role.ACCOUNTANT):
            email = f"{role.value.lower()}.{uid}@{slug_prefix}.kz"
            pwd = "TestPassword123!"
            user = User(
                email=email,
                full_name=f"{role.value} User",
                password_hash=hash_password(pwd),
                is_active=True,
            )
            db.add(user)
            await db.flush()
            db.add(TenantMembership(tenant_id=tenant.id, user_id=user.id, role=role.value))
            users[role.value] = (email, pwd)
        await db.commit()
        return {"tenant_id": tenant.id, "tenant_slug": tenant.slug, "users": users}


async def _login(client: AsyncClient, email: str, password: str, tenant_slug: str) -> str:
    resp = await client.post(
        "/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": tenant_slug},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["csrf_token"]


@pytest.mark.asyncio
async def test_health_endpoints(api_client: AsyncClient) -> None:
    live = await api_client.get("/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "alive"

    ready = await api_client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready", "database": "up"}


@pytest.mark.asyncio
async def test_auth_csrf_localization_and_rbac(api_client: AsyncClient) -> None:
    ctx = await _create_tenant_with_users("hannan")

    # Wrong password localized in Kazakh
    bad = await api_client.post(
        "/v1/auth/login",
        headers={"Accept-Language": "kk"},
        json={"email": ctx["users"]["OWNER"][0], "password": "WrongPassword123!"},
    )
    assert bad.status_code == 401
    assert "құпиясөз" in bad.json()["detail"].lower()

    # Login as OWNER
    owner_csrf = await _login(api_client, *ctx["users"]["OWNER"], ctx["tenant_slug"])
    me = await api_client.get("/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["role"] == "OWNER"

    # Cookie mutation without CSRF header MUST fail with 403
    no_csrf = await api_client.post(
        "/v1/admin/product-categories",
        json={"slug": "tandyr", "name_ru": "Тандыр", "name_kk": "Тандыр"},
    )
    assert no_csrf.status_code == 403
    assert no_csrf.json()["code"] == "CSRF_INVALID"

    # With valid CSRF header -> 201
    cat_resp = await api_client.post(
        "/v1/admin/product-categories",
        headers={"X-CSRF-Token": owner_csrf},
        json={"slug": "tandyr", "name_ru": "Тандырные лепешки", "name_kk": "Тандыр нандар"},
    )
    assert cat_resp.status_code == 201
    cat_id = cat_resp.json()["id"]

    # Create PIECE and KG products
    p_piece = await api_client.post(
        "/v1/admin/products",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "category_id": cat_id,
            "sku": "HN-001",
            "name_ru": "Лепешка классическая",
            "name_kk": "Классикалық нан",
            "unit": "PIECE",
            "qty_precision": 0,
            "base_price": "180.00",
            "min_order_qty": "10",
            "qty_step": "5",
        },
    )
    assert p_piece.status_code == 201
    assert p_piece.json()["base_price"] == "180.00"
    product_id = p_piece.json()["id"]

    p_kg = await api_client.post(
        "/v1/admin/products",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "category_id": cat_id,
            "sku": "HN-KG-001",
            "name_ru": "Тесто весовое",
            "name_kk": "Салмақты қамыр",
            "unit": "KG",
            "qty_precision": 2,
            "base_price": "620.00",
            "min_order_qty": "1.00",
            "qty_step": "0.50",
        },
    )
    assert p_kg.status_code == 201

    # Duplicate SKU in same tenant -> 409
    dup = await api_client.post(
        "/v1/admin/products",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "category_id": cat_id,
            "sku": "HN-001",
            "name_ru": "Дубликат",
            "name_kk": "Көшірме",
            "unit": "PIECE",
            "qty_precision": 0,
            "base_price": "200.00",
            "min_order_qty": "1",
            "qty_step": "1",
        },
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == "DUPLICATE_SKU"

    # BAKER can read products but CANNOT create products (403)
    baker_csrf = await _login(api_client, *ctx["users"]["BAKER"], ctx["tenant_slug"])
    baker_list = await api_client.get("/v1/admin/products")
    assert baker_list.status_code == 200
    assert len(baker_list.json()) == 2

    baker_create = await api_client.post(
        "/v1/admin/products",
        headers={"X-CSRF-Token": baker_csrf},
        json={
            "category_id": cat_id,
            "sku": "BAKER-TRY",
            "name_ru": "Попытка",
            "name_kk": "Әрекет",
            "unit": "PIECE",
            "qty_precision": 0,
            "base_price": "100.00",
            "min_order_qty": "1",
            "qty_step": "1",
        },
    )
    assert baker_create.status_code == 403

    # ADMIN cannot patch tenant settings (OWNER only -> 403)
    admin_csrf = await _login(api_client, *ctx["users"]["ADMIN"], ctx["tenant_slug"])
    admin_settings = await api_client.patch(
        "/v1/admin/settings",
        headers={"X-CSRF-Token": admin_csrf},
        json={"order_cutoff_time": "20:30:00"},
    )
    assert admin_settings.status_code == 403

    # ADMIN CAN archive product; archived product excluded by default and logged in audit_logs
    arch = await api_client.post(
        f"/v1/admin/products/{product_id}/archive",
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert arch.status_code == 200
    assert arch.json()["is_active"] is False

    active_only = await api_client.get("/v1/admin/products")
    assert len(active_only.json()) == 1
    with_archived = await api_client.get("/v1/admin/products?include_archived=true")
    assert len(with_archived.json()) == 2

    sf = get_session_factory()
    async with sf() as db:
        audits = (
            await db.execute(
                select(AuditLog).where(
                    AuditLog.tenant_id == ctx["tenant_id"],
                    AuditLog.action == "product.archived",
                )
            )
        ).scalars().all()
        assert len(audits) == 1


@pytest.mark.asyncio
async def test_strict_tenant_isolation_api_and_db_composite_fk(api_client: AsyncClient) -> None:
    tenant_a = await _create_tenant_with_users("alpha")
    tenant_b = await _create_tenant_with_users("beta")

    # Tenant A creates category & product
    csrf_a = await _login(api_client, *tenant_a["users"]["OWNER"], tenant_a["tenant_slug"])
    cat_a = (
        await api_client.post(
            "/v1/admin/product-categories",
            headers={"X-CSRF-Token": csrf_a},
            json={"slug": "bread", "name_ru": "Хлеб", "name_kk": "Нан"},
        )
    ).json()
    prod_a = (
        await api_client.post(
            "/v1/admin/products",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "category_id": cat_a["id"],
                "sku": "SHARED-SKU-01",
                "name_ru": "Хлеб Альфа",
                "name_kk": "Альфа наны",
                "unit": "PIECE",
                "qty_precision": 0,
                "base_price": "150.00",
                "min_order_qty": "1",
                "qty_step": "1",
            },
        )
    ).json()

    # Tenant B logs in
    csrf_b = await _login(api_client, *tenant_b["users"]["OWNER"], tenant_b["tenant_slug"])

    # Tenant B sees zero products from Tenant A
    list_b = await api_client.get("/v1/admin/products")
    assert list_b.status_code == 200
    assert list_b.json() == []

    # Tenant B cannot read, edit, or archive Tenant A's product (404 anti-IDOR)
    assert (await api_client.get(f"/v1/admin/products/{prod_a['id']}")).status_code == 404
    assert (
        await api_client.patch(
            f"/v1/admin/products/{prod_a['id']}",
            headers={"X-CSRF-Token": csrf_b},
            json={"base_price": "999.00"},
        )
    ).status_code == 404

    # Tenant B cannot link its product to Tenant A's category via API
    cross_api = await api_client.post(
        "/v1/admin/products",
        headers={"X-CSRF-Token": csrf_b},
        json={
            "category_id": cat_a["id"],
            "sku": "CROSS-01",
            "name_ru": "Чужая категория",
            "name_kk": "Бөтен санат",
            "unit": "PIECE",
            "qty_precision": 0,
            "base_price": "150.00",
            "min_order_qty": "1",
            "qty_step": "1",
        },
    )
    assert cross_api.status_code == 404

    # Tenant B CAN use same SKU in its own category
    cat_b = (
        await api_client.post(
            "/v1/admin/product-categories",
            headers={"X-CSRF-Token": csrf_b},
            json={"slug": "bread", "name_ru": "Хлеб Б", "name_kk": "Нан Б"},
        )
    ).json()
    same_sku_b = await api_client.post(
        "/v1/admin/products",
        headers={"X-CSRF-Token": csrf_b},
        json={
            "category_id": cat_b["id"],
            "sku": "SHARED-SKU-01",
            "name_ru": "Хлеб Бета",
            "name_kk": "Бета наны",
            "unit": "PIECE",
            "qty_precision": 0,
            "base_price": "160.00",
            "min_order_qty": "1",
            "qty_step": "1",
        },
    )
    assert same_sku_b.status_code == 201

    # Direct PostgreSQL cross-tenant FK violation check
    sf = get_session_factory()
    async with sf() as db:
        db.add(
            Product(
                tenant_id=tenant_b["tenant_id"],
                category_id=uuid.UUID(cat_a["id"]),
                sku="DB-CROSS-ATK",
                name_ru="DB Cross Attack",
                name_kk="DB Cross Attack",
                unit="PIECE",
                qty_precision=0,
                base_price=Decimal("100.00"),
                min_order_qty=Decimal("1"),
                qty_step=Decimal("1"),
            )
        )
        with pytest.raises(IntegrityError):
            await db.flush()
        await db.rollback()
