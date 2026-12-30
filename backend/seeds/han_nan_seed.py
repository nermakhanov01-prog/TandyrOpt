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

import app.core.models_registry  # noqa: F401
from app.core.config import get_settings
from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.customers.models import (
    CreditPolicy,
    Customer,
    CustomerCreditSettings,
    CustomerGroup,
    CustomerLocation,
    PaymentType,
    ReturnCreditPolicy,
)
from app.domains.customers.schemas import normalize_phone
from app.domains.dispatch.models import Driver, Route, RouteStop, Vehicle
from app.domains.pricing.models import CustomerPrice, DiscountPriority, PriceList, PriceListItem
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


async def _seed_logistics(db, tenant_id) -> None:
    user = (await db.execute(select(User).where(User.email == "driver@han-nan.kz"))).scalar_one()
    driver = (
        await db.execute(select(Driver).where(Driver.tenant_id == tenant_id, Driver.user_id == user.id))
    ).scalar_one_or_none()
    if driver is None:
        vehicle = Vehicle(tenant_id=tenant_id, plate_number="101HNN02", model="Hyundai Porter", capacity_kg=Decimal("1000"))
        db.add(vehicle)
        await db.flush()
        driver = Driver(tenant_id=tenant_id, user_id=user.id, full_name=user.full_name, phone="+77010000101",
                        vehicle_id=vehicle.id)
        db.add(driver)
        await db.flush()
    route = (await db.execute(select(Route).where(Route.tenant_id == tenant_id, Route.code == "R1"))).scalar_one_or_none()
    if route is None:
        route = Route(tenant_id=tenant_id, code="R1", name="Центр", default_driver_id=driver.id,
                      default_vehicle_id=driver.vehicle_id)
        db.add(route)
        await db.flush()
        locations = (
            await db.execute(
                select(CustomerLocation).where(CustomerLocation.tenant_id == tenant_id).order_by(CustomerLocation.address)
            )
        ).scalars().all()
        for idx, loc in enumerate(locations, start=1):
            db.add(RouteStop(tenant_id=tenant_id, route_id=route.id, customer_location_id=loc.id, stop_order=idx))
            loc.route_id = loc.route_id or route.id


async def run_seed() -> None:
    if get_settings().environment not in ("development", "test"):
        raise SystemExit("Demo seed is disabled outside development.")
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

        # Seed HAN-NAN pilot customer groups & wholesale shops (idempotent)
        groups_by_code: dict[str, CustomerGroup] = {}
        for code, name_ru, name_kk in [
            ("retail-mini", "Магазины у дома", "Үй жанындағы дүкендер"),
            ("supermarket", "Супермаркеты и сети", "Супермаркеттер мен желілер"),
            ("horeca", "Кафе и столовые (HoReCa)", "Кафелер мен асханалар"),
        ]:
            grp = (
                await db.execute(
                    select(CustomerGroup).where(
                        CustomerGroup.tenant_id == tenant.id,
                        CustomerGroup.code == code,
                    )
                )
            ).scalar_one_or_none()
            if grp is None:
                grp = CustomerGroup(
                    tenant_id=tenant.id, code=code, name_ru=name_ru, name_kk=name_kk
                )
                db.add(grp)
                await db.flush()
            groups_by_code[code] = grp

        demo_customers = [
            {
                "shop_name": "Магазин «Береке»",
                "legal_name": "ИП Сериков Б.К.",
                "contact_person": "Бауыржан Сериков",
                "phone": "+77012223344",
                "group": "retail-mini",
                "payment_type": PaymentType.MIXED,
                "term_days": 7,
                "credit_limit": Decimal("150000.00"),
                "policy": CreditPolicy.WARN_ONLY,
                "pin": "1234",
                "locations": [
                    ("Точка №1 (Абая)", "г. Алматы, пр. Абая 44", "Алмалинский", True),
                    ("Точка №2 (Орбита)", "г. Алматы, мкр. Орбита-2, д. 18", "Бостандыкский", False),
                ],
            },
            {
                "shop_name": "Минимаркет «Дастархан»",
                "legal_name": "ТОО Дастархан Фуд",
                "contact_person": "Гульнара Омарова",
                "phone": "+77025556677",
                "group": "supermarket",
                "payment_type": PaymentType.INVOICE,
                "term_days": 14,
                "credit_limit": Decimal("400000.00"),
                "policy": CreditPolicy.REQUIRE_MANAGER_APPROVAL,
                "pin": "5678",
                "locations": [
                    ("Центральный", "г. Алматы, ул. Тимирязева 82", "Бостандыкский", True),
                ],
            },
            {
                "shop_name": "Гастроном «Алтын Нан»",
                "legal_name": None,
                "contact_person": "Асхат Нурпеисов",
                "phone": "+77078889900",
                "group": "retail-mini",
                "payment_type": PaymentType.CASH,
                "term_days": 0,
                "credit_limit": Decimal("0.00"),
                "policy": CreditPolicy.BLOCK_ORDER,
                "pin": None,
                "locations": [
                    ("Основная точка", "г. Алматы, ул. Саина 15", "Ауэзовский", True),
                ],
            },
        ]

        for c in demo_customers:
            norm_phone = normalize_phone(c["phone"])
            existing_cust = (
                await db.execute(
                    select(Customer).where(
                        Customer.tenant_id == tenant.id,
                        Customer.phone_normalized == norm_phone,
                    )
                )
            ).scalar_one_or_none()
            if existing_cust is None:
                cust = Customer(
                    tenant_id=tenant.id,
                    customer_group_id=groups_by_code[c["group"]].id,
                    shop_name=c["shop_name"],
                    legal_name=c["legal_name"],
                    contact_person=c["contact_person"],
                    phone=c["phone"],
                    phone_normalized=norm_phone,
                    whatsapp=c["phone"],
                    payment_type=c["payment_type"].value,
                    allowed_payment_methods=["CASH", "BANK_TRANSFER", "QR"],
                    payment_term_days=c["term_days"],
                    preferred_delivery_time="06:30–08:00",
                    step_up_pin_hash=hash_password(c["pin"]) if c["pin"] else None,
                )
                db.add(cust)
                await db.flush()
                for label, address, district, is_primary in c["locations"]:
                    db.add(
                        CustomerLocation(
                            tenant_id=tenant.id,
                            customer_id=cust.id,
                            label=label,
                            address=address,
                            district=district,
                            preferred_delivery_time="06:30–08:00",
                            is_primary=is_primary,
                        )
                    )
                db.add(
                    CustomerCreditSettings(
                        tenant_id=tenant.id,
                        customer_id=cust.id,
                        credit_limit=c["credit_limit"],
                        payment_term_days=c["term_days"],
                        credit_policy=c["policy"].value,
                        returns_allowed=True,
                        return_credit_policy=ReturnCreditPolicy.APPROVAL_REQUIRED.value,
                    )
                )

        await db.flush()

        # ── Stage 3: Pilot Price Lists & Individual Customer Prices ────────
        products_by_sku = {
            p.sku: p
            for p in (
                await db.execute(select(Product).where(Product.tenant_id == tenant.id))
            ).scalars().all()
        }

        price_list_specs = [
            {
                "code": "wholesale-std",
                "name": "Оптовый стандарт (HAN-NAN)",
                "delivery_fee": Decimal("1500.00"),
                "free_delivery_threshold": Decimal("15000.00"),
                "volume_discount_tiers": [
                    {"min_total": "30000.00", "percent": "3.00"},
                    {"min_total": "60000.00", "percent": "5.00"},
                ],
                "fixed_discount_amount": Decimal("0.00"),
                "discount_priority": DiscountPriority.BEST_SINGLE.value,
                "items": {
                    "HN-TND-001": Decimal("170.00"),
                    "HN-SMS-001": Decimal("300.00"),
                },
                "groups": ["retail-mini", "horeca"],
            },
            {
                "code": "vip-chain",
                "name": "Сети и супермаркеты (VIP)",
                "delivery_fee": Decimal("0.00"),
                "free_delivery_threshold": Decimal("0.00"),
                "volume_discount_tiers": [
                    {"min_total": "50000.00", "percent": "5.00"},
                    {"min_total": "100000.00", "percent": "8.00"},
                ],
                "fixed_discount_amount": Decimal("1500.00"),
                "discount_priority": DiscountPriority.BEST_SINGLE.value,
                "items": {
                    "HN-TND-001": Decimal("165.00"),
                    "HN-TND-002": Decimal("240.00"),
                    "HN-SMS-001": Decimal("290.00"),
                    "HN-PST-001": Decimal("410.00"),
                },
                "groups": ["supermarket"],
            },
        ]

        for spec in price_list_specs:
            pl = (
                await db.execute(
                    select(PriceList).where(
                        PriceList.tenant_id == tenant.id, PriceList.code == spec["code"]
                    )
                )
            ).scalar_one_or_none()
            if pl is None:
                pl = PriceList(
                    tenant_id=tenant.id,
                    code=spec["code"],
                    name=spec["name"],
                    version=1,
                    volume_discount_tiers=spec["volume_discount_tiers"],
                    fixed_discount_amount=spec["fixed_discount_amount"],
                    discount_priority=spec["discount_priority"],
                    delivery_fee=spec["delivery_fee"],
                    free_delivery_threshold=spec["free_delivery_threshold"],
                    is_active=True,
                )
                db.add(pl)
                await db.flush()
            for sku, uprice in spec["items"].items():
                prod = products_by_sku.get(sku)
                if prod is None:
                    continue
                pli = (
                    await db.execute(
                        select(PriceListItem).where(
                            PriceListItem.tenant_id == tenant.id,
                            PriceListItem.price_list_id == pl.id,
                            PriceListItem.product_id == prod.id,
                        )
                    )
                ).scalar_one_or_none()
                if pli is None:
                    db.add(
                        PriceListItem(
                            tenant_id=tenant.id,
                            price_list_id=pl.id,
                            product_id=prod.id,
                            unit_price=uprice,
                        )
                    )
            for grp_code in spec["groups"]:
                grp = groups_by_code.get(grp_code)
                if grp is not None and grp.default_price_list_id is None:
                    grp.default_price_list_id = pl.id

        # Individual customer price override for first pilot shop ("Береке") on HN-TND-001
        bereke = (
            await db.execute(
                select(Customer).where(
                    Customer.tenant_id == tenant.id,
                    Customer.phone_normalized == normalize_phone("+77012223344"),
                )
            )
        ).scalar_one_or_none()
        lep_classic = products_by_sku.get("HN-TND-001")
        if bereke is not None and lep_classic is not None:
            existing_cp = (
                await db.execute(
                    select(CustomerPrice).where(
                        CustomerPrice.tenant_id == tenant.id,
                        CustomerPrice.customer_id == bereke.id,
                        CustomerPrice.product_id == lep_classic.id,
                    )
                )
            ).scalar_one_or_none()
            if existing_cp is None:
                db.add(
                    CustomerPrice(
                        tenant_id=tenant.id,
                        customer_id=bereke.id,
                        product_id=lep_classic.id,
                        unit_price=Decimal("160.00"),
                        version=1,
                    )
                )

        await db.flush()
        await _seed_logistics(db, tenant.id)
        await db.commit()
    await close_db()
    print("Seeded HAN-NAN pilot tenant, 6 staff roles, 6 categories, 6 products, 3 groups, 3 customers, and 2 price lists.")


if __name__ == "__main__":
    asyncio.run(run_seed())
