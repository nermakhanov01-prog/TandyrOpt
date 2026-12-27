"""
Separate pilot/demo seed script for Bakery HAN-NAN.
Strictly separated from production migrations (Spec §8).
Idempotent: safe to run multiple times without duplicating records.
"""
from __future__ import annotations

import asyncio
from datetime import time
from decimal import Decimal

from sqlalchemy import select

from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.products.models import Product, ProductCategory, ProductUnit, ReserveType
from app.domains.tenants.models import Tenant, TenantSettings

DEMO_STAFF = [
    ("owner@han-nan.kz", "Нурлан Сагынтаев", Role.OWNER, "HanNanOwner123!"),
    ("admin@han-nan.kz", "Айгуль Касымова", Role.ADMIN, "HanNanAdmin123!"),
    ("operator@han-nan.kz", "Мадина Серикова", Role.OPERATOR, "HanNanOper123!"),
    ("baker@han-nan.kz", "Ержан Алимов", Role.BAKER, "HanNanBaker123!"),
    ("driver@han-nan.kz", "Тимур Жумабаев", Role.DRIVER, "HanNanDriver123!"),
    ("accountant@han-nan.kz", "Динара Ахметова", Role.ACCOUNTANT, "HanNanAcc123!"),
]

DEMO_CATEGORIES = [
    ("tandyr-lepeshki", "Тандырные лепешки", "Тандыр нандар", 10),
    ("bread", "Хлеб", "Нан", 20),
    ("samsa", "Самса", "Самса", 30),
    ("pastry", "Выпечка", "Пісірме", 40),
    ("semi-finished", "Полуфабрикаты", "Жартылай фабрикаттар", 50),
    ("other", "Другая продукция", "Басқа өнімдер", 60),
]

DEMO_PRODUCTS = [
    (
        "tandyr-lepeshki",
        "HN-TND-001",
        "Лепешка тандырная классическая (250 г)",
        "Классикалық тандыр нан (250 г)",
        "Свежая горячая лепешка из тандыра с кунжутом.",
        "Күнжіт қосылған жаңа піскен тандыр нан.",
        ProductUnit.PIECE,
        0,
        Decimal("180.00"),
        Decimal("95.00"),
        Decimal("10"),
        Decimal("10"),
        ReserveType.PERCENT,
        Decimal("5"),
        10,
    ),
    (
        "tandyr-lepeshki",
        "HN-TND-002",
        "Лепешка тандырная большая «Ханская» (400 г)",
        "Үлкен «Хан» тандыр наны (400 г)",
        "Пышная праздничная лепешка для крупных магазинов.",
        "Ірі дүкендерге арналған үлкен тандыр нан.",
        ProductUnit.PIECE,
        0,
        Decimal("260.00"),
        Decimal("140.00"),
        Decimal("10"),
        Decimal("5"),
        ReserveType.FIXED,
        Decimal("20"),
        20,
    ),
    (
        "bread",
        "HN-BRD-001",
        "Хлеб формовой пшеничный (550 г)",
        "Бидай қалыпты нан (550 г)",
        "Ежедневный пшеничный хлеб первого сорта.",
        "Бірінші сұрыпты күнделікті бидай наны.",
        ProductUnit.PIECE,
        0,
        Decimal("170.00"),
        Decimal("105.00"),
        Decimal("10"),
        Decimal("10"),
        ReserveType.PERCENT,
        Decimal("3"),
        30,
    ),
    (
        "samsa",
        "HN-SMS-001",
        "Самса тандырная с говядиной",
        "Сиыр етімен тандыр самсасы",
        "Хрустящее слоеное тесто, рубленая говядина и лук.",
        "Қытырлақ қатпарлы қамыр, туралған сиыр еті және пияз.",
        ProductUnit.PIECE,
        0,
        Decimal("320.00"),
        Decimal("195.00"),
        Decimal("10"),
        Decimal("5"),
        ReserveType.FIXED,
        Decimal("15"),
        40,
    ),
    (
        "pastry",
        "HN-PST-001",
        "Баурсаки домашние (упаковка 500 г)",
        "Үй бауырсағы (500 г қаптама)",
        "Фасованные баурсаки для сетевой и розничной выкладки.",
        "Бөлшек саудаға арналған қапталған бауырсақ.",
        ProductUnit.PACK,
        0,
        Decimal("450.00"),
        Decimal("240.00"),
        Decimal("5"),
        Decimal("5"),
        ReserveType.FIXED,
        Decimal("10"),
        50,
    ),
    (
        "semi-finished",
        "HN-SMF-001",
        "Тесто дрожжевое охлажденное",
        "Салқындатылған ашытқы қамыр",
        "Весовое тесто высшего сорта для партнерских точек.",
        "Серіктес нүктелерге арналған жоғары сұрыпты қамыр.",
        ProductUnit.KG,
        2,
        Decimal("620.00"),
        Decimal("380.00"),
        Decimal("1.00"),
        Decimal("0.50"),
        ReserveType.FIXED,
        Decimal("2.00"),
        60,
    ),
]


async def run_seed() -> None:
    session_factory = get_session_factory()
    async with session_factory() as db:
        tenant = (
            await db.execute(select(Tenant).where(Tenant.slug == "han-nan"))
        ).scalar_one_or_none()
        if tenant is None:
            tenant = Tenant(slug="han-nan", name="HAN-NAN Bakery", default_currency="KZT")
            db.add(tenant)
            await db.flush()

            db.add(
                TenantSettings(
                    tenant_id=tenant.id,
                    timezone="Asia/Almaty",
                    order_cutoff_time=time(21, 0, 0),
                    cutoff_lead_days=1,
                    default_credit_policy="WARN_ONLY",
                    default_delivery_fee=Decimal("0.00"),
                    free_delivery_threshold=Decimal("15000.00"),
                    default_locale="ru",
                    brand_theme={
                        "brand_name": "HAN-NAN",
                        "bg": "#FAF5EE",
                        "ink": "#3B2618",
                        "accent": "#D97706",
                    },
                )
            )
            await db.flush()

        for email, full_name, role, raw_password in DEMO_STAFF:
            user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if user is None:
                user = User(
                    email=email,
                    full_name=full_name,
                    password_hash=hash_password(raw_password),
                    is_active=True,
                )
                db.add(user)
                await db.flush()

            membership = (
                await db.execute(
                    select(TenantMembership).where(
                        TenantMembership.tenant_id == tenant.id,
                        TenantMembership.user_id == user.id,
                    )
                )
            ).scalar_one_or_none()
            if membership is None:
                db.add(
                    TenantMembership(
                        tenant_id=tenant.id,
                        user_id=user.id,
                        role=role.value,
                        is_active=True,
                    )
                )

        categories_by_slug: dict[str, ProductCategory] = {}
        for slug, name_ru, name_kk, sort_order in DEMO_CATEGORIES:
            cat = (
                await db.execute(
                    select(ProductCategory).where(
                        ProductCategory.tenant_id == tenant.id,
                        ProductCategory.slug == slug,
                    )
                )
            ).scalar_one_or_none()
            if cat is None:
                cat = ProductCategory(
                    tenant_id=tenant.id,
                    slug=slug,
                    name_ru=name_ru,
                    name_kk=name_kk,
                    sort_order=sort_order,
                    is_active=True,
                )
                db.add(cat)
                await db.flush()
            categories_by_slug[slug] = cat

        for (
            cat_slug,
            sku,
            name_ru,
            name_kk,
            desc_ru,
            desc_kk,
            unit,
            precision,
            base_price,
            cost_price,
            min_qty,
            step_qty,
            res_type,
            res_val,
            sort_order,
        ) in DEMO_PRODUCTS:
            existing = (
                await db.execute(
                    select(Product).where(Product.tenant_id == tenant.id, Product.sku == sku)
                )
            ).scalar_one_or_none()
            if existing is None:
                db.add(
                    Product(
                        tenant_id=tenant.id,
                        category_id=categories_by_slug[cat_slug].id,
                        sku=sku,
                        name_ru=name_ru,
                        name_kk=name_kk,
                        description_ru=desc_ru,
                        description_kk=desc_kk,
                        unit=unit.value,
                        qty_precision=precision,
                        base_price=base_price,
                        cost_price=cost_price,
                        min_order_qty=min_qty,
                        qty_step=step_qty,
                        default_reserve_type=res_type.value,
                        default_reserve_value=res_val,
                        is_active=True,
                        sort_order=sort_order,
                    )
                )

        await db.commit()
    await close_db()
    print("Seeded HAN-NAN pilot tenant, 6 staff roles, 6 categories, and 6 wholesale products.")


if __name__ == "__main__":
    asyncio.run(run_seed())
