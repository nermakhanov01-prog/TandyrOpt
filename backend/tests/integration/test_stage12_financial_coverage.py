"""Stage 12: Exhaustive Financial & Pricing Branch Coverage Suite (>= 95% target)."""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.core.database import close_db, get_session_factory
from app.core.errors import AppError
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.customers.models import (
    CreditPolicy,
    Customer,
    CustomerCreditSettings,
    CustomerGroup,
    CustomerLocation,
)
from app.domains.dispatch.models import Delivery, DeliveryItem, Dispatch, Driver
from app.domains.finance.ar_service import (
    AgingBucket,
    build_whatsapp_reminder_url,
    classify_aging_bucket,
    compute_ar_aging,
    evaluate_credit_control,
    generate_overdue_reminders,
)
from app.domains.finance.models import (
    AllocationMode,
    CashCollectionStatus,
    LedgerOperationType,
    PaymentMethod,
)
from app.domains.finance.schemas import (
    CashHandoverRequest,
    DriverCashCollectRequest,
    ExplicitAllocationInput,
    ManualAdjustmentRequest,
    PaymentCreateRequest,
)
from app.domains.finance.service import (
    confirm_payment,
    create_manual_adjustment,
    create_payment,
    get_customer_balance,
    post_delivery_charge,
    post_ledger_entry,
    post_return_credit,
    record_cash_handover,
    record_driver_cash_collection,
    reverse_ledger_entry,
)
from app.domains.orders.models import Order, OrderItem, OrderStatus
from app.domains.pricing.models import DiscountPriority, PriceSource
from app.domains.pricing.schemas import (
    CustomerPriceUpsert,
    PriceListCreate,
    PriceListItemInput,
    PriceListUpdate,
    QuoteItemInput,
    QuoteRequest,
    VolumeDiscountTier,
)
from app.domains.pricing.service import (
    assign_price_list_to_customer,
    assign_price_list_to_group,
    compute_delivery_fee,
    compute_non_stacking_discount,
    create_customer_quote,
    create_price_list,
    delete_customer_price,
    list_customer_prices,
    list_price_lists,
    resolve_customer_pricing_context,
    update_price_list,
    upsert_customer_price,
    upsert_price_list_items,
    validate_product_qty_rules,
)
from app.domains.products.models import Product, ProductCategory, ProductUnit
from app.domains.returns.models import ReturnCondition, ReturnStatus, ReturnType
from app.domains.returns.schemas import ReturnCreateRequest, ReturnItemCreate
from app.domains.returns.service import (
    approve_return,
    create_return,
    list_returns,
    reject_return,
)
from app.domains.tenants.models import Tenant, TenantSettings


@pytest.fixture(autouse=True)
async def _reset_db_pool():
    yield
    await close_db()


async def _setup_fin_fixture(db):
    slug = f"fincov-{uuid.uuid4().hex[:6]}"
    t = Tenant(name="FinCov", slug=slug, default_currency="KZT", is_active=True)
    db.add(t)
    await db.flush()
    db.add(
        TenantSettings(
            tenant_id=t.id,
            default_delivery_fee=Decimal("1000.00"),
            free_delivery_threshold=Decimal("10000.00"),
        )
    )
    owner = User(
        email=f"o@{slug}.kz", full_name="Owner",
        password_hash=hash_password("Pass123!"), is_active=True,
    )
    drv_u = User(
        email=f"d@{slug}.kz", full_name="Drv",
        password_hash=hash_password("Pass123!"), is_active=True,
    )
    db.add_all([owner, drv_u])
    await db.flush()
    db.add_all([
        TenantMembership(tenant_id=t.id, user_id=owner.id, role=Role.OWNER.value),
        TenantMembership(tenant_id=t.id, user_id=drv_u.id, role=Role.DRIVER.value),
    ])
    drv = Driver(tenant_id=t.id, user_id=drv_u.id, full_name="Driver Cov", phone="+7701")
    grp = CustomerGroup(tenant_id=t.id, code="vip", name_ru="VIP", name_kk="VIP")
    cat = ProductCategory(tenant_id=t.id, slug="bread", name_ru="Хлеб", name_kk="Нан")
    db.add_all([drv, grp, cat])
    await db.flush()
    p1 = Product(
        tenant_id=t.id, category_id=cat.id, sku=f"P1-{uuid.uuid4().hex[:5]}",
        name_ru="Нан 1", name_kk="Нан 1", unit=ProductUnit.PIECE.value,
        base_price=Decimal("200.00"), min_order_qty=Decimal("2"), qty_step=Decimal("2"), is_active=True,
    )
    p2 = Product(
        tenant_id=t.id, category_id=cat.id, sku=f"P2-{uuid.uuid4().hex[:5]}",
        name_ru="Нан 2", name_kk="Нан 2", unit=ProductUnit.PIECE.value,
        base_price=Decimal("300.00"), min_order_qty=Decimal("1"), qty_step=Decimal("1"), is_active=True,
    )
    db.add_all([p1, p2])
    c = Customer(
        tenant_id=t.id, customer_group_id=grp.id, shop_name="Shop Cov",
        contact_person="A", phone="+77011112233", phone_normalized="+77011112233", is_active=True,
    )
    db.add(c)
    await db.flush()
    loc = CustomerLocation(
        tenant_id=t.id, customer_id=c.id, label="Main", address="Str 1", is_primary=True, is_active=True,
    )
    db.add(loc)
    await db.commit()
    return t, owner, drv, grp, c, loc, p1, p2


@pytest.mark.asyncio
async def test_finance_service_complete_branch_coverage():
    async with get_session_factory()() as db:
        t, owner, drv, _, c, loc, p1, _ = await _setup_fin_fixture(db)
        tid, oid, drv_id, cid, loc_id = t.id, owner.id, drv.id, c.id, loc.id

        # Zero amount rejected
        with pytest.raises(AppError):
            await post_ledger_entry(
                db, tenant_id=t.id, customer_id=c.id,
                operation_type=LedgerOperationType.DELIVERY_CHARGE,
                amount_signed=Decimal("0.00"), effective_date=date.today(), reason="zero",
            )
        # Missing customer -> 404
        with pytest.raises(AppError):
            await post_ledger_entry(
                db, tenant_id=t.id, customer_id=uuid.uuid4(),
                operation_type=LedgerOperationType.DELIVERY_CHARGE,
                amount_signed=Decimal("10.00"), effective_date=date.today(), reason="missing",
            )
        # Idempotent ledger entry replay
        idem = f"idem-{uuid.uuid4().hex}"
        e1 = await post_ledger_entry(
            db, tenant_id=t.id, customer_id=c.id,
            operation_type=LedgerOperationType.OPENING_BALANCE,
            amount_signed=Decimal("1000.00"), effective_date=date.today() - timedelta(days=40),
            due_date=date.today() - timedelta(days=35), reason="open", idempotency_key=idem,
        )
        e1_dup = await post_ledger_entry(
            db, tenant_id=t.id, customer_id=c.id,
            operation_type=LedgerOperationType.OPENING_BALANCE,
            amount_signed=Decimal("1000.00"), effective_date=date.today(), reason="open", idempotency_key=idem,
        )
        assert e1.id == e1_dup.id

        # Zero delivery charge & zero return credit return None
        assert await post_delivery_charge(
            db, tenant_id=t.id, customer_id=c.id, order_id=uuid.uuid4(),
            delivery_id=uuid.uuid4(), delivered_total=Decimal("0.00"),
            delivery_date=date.today(), actor_user_id=owner.id,
        ) is None
        assert await post_return_credit(
            db, tenant_id=t.id, customer_id=c.id, order_id=uuid.uuid4(),
            delivery_id=uuid.uuid4(), return_id=uuid.uuid4(),
            credit_amount=Decimal("0.00"), actor_user_id=owner.id,
        ) is None

        # Create real order & delivery for post_delivery_charge
        order = Order(
            tenant_id=tid, customer_id=cid, customer_location_id=loc_id,
            order_number=f"ORD-{uuid.uuid4().hex[:6]}", status=OrderStatus.DELIVERED.value,
            payment_method="CASH", order_business_date=date.today(), production_date=date.today(),
            delivery_date=date.today(), pricing_version="v1", subtotal_amount=Decimal("500.00"),
            discount_amount=Decimal("0.00"), delivery_fee=Decimal("0.00"),
            total_amount=Decimal("500.00"), currency="KZT",
        )
        db.add(order)
        await db.flush()
        disp = Dispatch(
            tenant_id=tid, dispatch_number=f"DSP-{uuid.uuid4().hex[:6]}",
            delivery_date=date.today(), driver_id=drv_id, status="COMPLETED",
        )
        db.add(disp)
        await db.flush()
        deliv = Delivery(
            tenant_id=tid, dispatch_id=disp.id, order_id=order.id, driver_id=drv_id,
            status="DELIVERED_FULL", delivered_subtotal=Decimal("500.00"),
            delivered_total=Decimal("500.00"),
        )
        db.add(deliv)
        await db.flush()
        ch2 = await post_delivery_charge(
            db, tenant_id=t.id, customer_id=c.id, order_id=order.id,
            delivery_id=deliv.id, delivered_total=Decimal("500.00"),
            delivery_date=date.today(), actor_user_id=owner.id,
        )
        assert ch2 is not None

        # Duplicate delivery charge triggers IntegrityError -> 409 DUPLICATE_LEDGER_ENTRY
        with pytest.raises(AppError) as dup_exc:
            await post_delivery_charge(
                db, tenant_id=t.id, customer_id=c.id, order_id=order.id,
                delivery_id=deliv.id, delivered_total=Decimal("500.00"),
                delivery_date=date.today(), actor_user_id=owner.id,
            )
        assert dup_exc.value.status_code == 409
        await db.rollback()

        # Re-post opening balance & test payments (invalid method, pending->confirm, double confirm, explicit alloc, errors)
        e_open = await post_ledger_entry(
            db, tenant_id=tid, customer_id=cid,
            operation_type=LedgerOperationType.OPENING_BALANCE,
            amount_signed=Decimal("1000.00"), effective_date=date.today() - timedelta(days=10),
            due_date=date.today() - timedelta(days=10), reason="open",
        )
        await db.commit()
        e_open_id = e_open.id

        with pytest.raises(AppError):
            await create_payment(
                db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
                payload=PaymentCreateRequest(customer_id=cid, method="BITCOIN", amount=Decimal("100")),
            )

        # Explicit allocation exceeding payment -> 422
        with pytest.raises(AppError):
            await create_payment(
                db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
                payload=PaymentCreateRequest(
                    customer_id=cid, method=PaymentMethod.CASH.value, amount=Decimal("100.00"),
                    allocation_mode=AllocationMode.EXPLICIT.value,
                    explicit_allocations=[ExplicitAllocationInput(charge_ledger_entry_id=e_open_id, allocated_amount=Decimal("200.00"))],
                ),
            )
        await db.rollback()

        # Explicit allocation missing charge -> 404
        with pytest.raises(AppError):
            await create_payment(
                db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
                payload=PaymentCreateRequest(
                    customer_id=cid, method=PaymentMethod.CASH.value, amount=Decimal("100.00"),
                    allocation_mode=AllocationMode.EXPLICIT.value,
                    explicit_allocations=[ExplicitAllocationInput(charge_ledger_entry_id=uuid.uuid4(), allocated_amount=Decimal("50.00"))],
                ),
            )
        await db.rollback()

        # Explicit allocation valid + idempotency replay
        pay_idem = f"pay-{uuid.uuid4().hex}"
        p_exp = await create_payment(
            db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
            payload=PaymentCreateRequest(
                customer_id=cid, method=PaymentMethod.CASH.value, amount=Decimal("300.00"), auto_confirm=True,
                allocation_mode=AllocationMode.EXPLICIT.value,
                explicit_allocations=[ExplicitAllocationInput(charge_ledger_entry_id=e_open_id, allocated_amount=Decimal("300.00"))],
            ),
            idempotency_key=pay_idem,
        )
        p_exp_dup = await create_payment(
            db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
            payload=PaymentCreateRequest(customer_id=cid, method=PaymentMethod.CASH.value, amount=Decimal("300.00")),
            idempotency_key=pay_idem,
        )
        assert p_exp.id == p_exp_dup.id

        # Pending payment -> confirm -> double confirm 409 & missing payment 404
        p_pend = await create_payment(
            db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
            payload=PaymentCreateRequest(customer_id=cid, method=PaymentMethod.BANK_TRANSFER.value, amount=Decimal("200.00"), auto_confirm=False),
        )
        await confirm_payment(db, tenant_id=tid, payment_id=p_pend.id, actor_user_id=oid, actor_role=Role.OWNER.value)
        with pytest.raises(AppError) as c_err:
            await confirm_payment(db, tenant_id=tid, payment_id=p_pend.id, actor_user_id=oid, actor_role=Role.OWNER.value)
        assert c_err.value.status_code == 409
        with pytest.raises(AppError) as nf_err:
            await confirm_payment(db, tenant_id=tid, payment_id=uuid.uuid4(), actor_user_id=oid, actor_role=Role.OWNER.value)
        assert nf_err.value.status_code == 404

        # Manual adjustments (debit, credit, invalid op)
        with pytest.raises(AppError):
            await create_manual_adjustment(
                db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
                payload=ManualAdjustmentRequest(customer_id=cid, operation_type="DELIVERY_CHARGE", amount=Decimal("10"), reason="bad"),
            )
        adj_cr = await create_manual_adjustment(
            db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
            payload=ManualAdjustmentRequest(
                customer_id=cid, operation_type=LedgerOperationType.MANUAL_ADJUSTMENT_CREDIT.value,
                amount=Decimal("50.00"), reason="Goodwill credit",
            ),
        )
        assert adj_cr.amount_signed == Decimal("-50.00")

        # Reverse missing entry -> 404, reverse reversal -> 422, reverse payment entry (deactivates allocations)
        with pytest.raises(AppError):
            await reverse_ledger_entry(
                db, tenant_id=tid, entry_id=uuid.uuid4(),
                actor_user_id=oid, actor_role=Role.OWNER.value, reason="missing",
            )
        rev_cr = await reverse_ledger_entry(
            db, tenant_id=tid, entry_id=adj_cr.id,
            actor_user_id=oid, actor_role=Role.OWNER.value, reason="undo credit",
        )
        with pytest.raises(AppError):
            await reverse_ledger_entry(
                db, tenant_id=tid, entry_id=rev_cr.id,
                actor_user_id=oid, actor_role=Role.OWNER.value, reason="cannot reverse reversal",
            )

        # Find payment ledger entry and reverse it so payment becomes REVERSED & allocations inactive
        from sqlalchemy import select
        from app.domains.finance.models import FinancialLedgerEntry
        pay_le = (
            await db.execute(select(FinancialLedgerEntry).where(FinancialLedgerEntry.payment_id == p_exp.id))
        ).scalar_one()
        await reverse_ledger_entry(
            db, tenant_id=tid, entry_id=pay_le.id,
            actor_user_id=oid, actor_role=Role.OWNER.value, reason="refund",
        )

        # Driver cash collection + idempotent replay + cash handover with discrepancy
        from app.domains.dispatch.models import DispatchItem
        cc_order = Order(
            tenant_id=tid, customer_id=cid, customer_location_id=loc_id,
            order_number=f"ORD-{uuid.uuid4().hex[:6]}", status=OrderStatus.DISPATCHED.value,
            payment_method="CASH", order_business_date=date.today(), production_date=date.today(),
            delivery_date=date.today(), pricing_version="v1", subtotal_amount=Decimal("400.00"),
            discount_amount=Decimal("0.00"), delivery_fee=Decimal("0.00"),
            total_amount=Decimal("400.00"), currency="KZT",
        )
        cc_disp = Dispatch(tenant_id=tid, dispatch_number=f"DSP-{uuid.uuid4().hex[:6]}",
                           delivery_date=date.today(), driver_id=drv_id, status="LOADED")
        db.add_all([cc_order, cc_disp])
        await db.flush()
        db.add(DispatchItem(tenant_id=tid, dispatch_id=cc_disp.id, order_id=cc_order.id, stop_order=1))
        await db.commit()
        cc_idem = f"cc-{uuid.uuid4().hex}"
        cc1 = await record_driver_cash_collection(
            db, tenant_id=tid, driver_id=drv_id, actor_user_id=oid, actor_role=Role.DRIVER.value,
            payload=DriverCashCollectRequest(customer_id=cid, amount=Decimal("400.00")),
            idempotency_key=cc_idem,
        )
        cc1_dup = await record_driver_cash_collection(
            db, tenant_id=tid, driver_id=drv_id, actor_user_id=oid, actor_role=Role.DRIVER.value,
            payload=DriverCashCollectRequest(customer_id=cid, amount=Decimal("400.00")),
            idempotency_key=cc_idem,
        )
        assert cc1.id == cc1_dup.id

        ho = await record_cash_handover(
            db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
            payload=CashHandoverRequest(driver_id=drv_id, actual_amount=Decimal("350.00"), notes="Short 50"),
        )
        assert ho.discrepancy_amount == Decimal("-50.00")
        await db.refresh(cc1)
        assert cc1.status == CashCollectionStatus.DISCREPANCY.value

        bal, cnt = await get_customer_balance(db, tenant_id=tid, customer_id=cid)
        assert cnt > 0
        assert isinstance(bal, Decimal)


@pytest.mark.asyncio
async def test_ar_service_complete_branch_coverage():
    # Pure unit checks for classify_aging_bucket & WhatsApp KK/RU
    ref = date(2026, 6, 1)
    assert classify_aging_bucket(None, ref) == (AgingBucket.NOT_DUE, 0)
    assert classify_aging_bucket(date(2026, 6, 5), ref) == (AgingBucket.NOT_DUE, 0)
    assert classify_aging_bucket(date(2026, 5, 31), ref) == (AgingBucket.OVERDUE_1_7, 1)
    assert classify_aging_bucket(date(2026, 5, 20), ref) == (AgingBucket.OVERDUE_8_14, 12)
    assert classify_aging_bucket(date(2026, 5, 10), ref) == (AgingBucket.OVERDUE_15_30, 22)
    assert classify_aging_bucket(date(2026, 4, 1), ref) == (AgingBucket.OVERDUE_31_PLUS, 61)

    t_kk, u_kk = build_whatsapp_reminder_url(phone="+7701", shop_name="Арай", debt_amount=Decimal("500"), overdue_days=5, locale="kk")
    assert "берешек" in t_kk and u_kk.startswith("https://wa.me/")
    t_ru, u_ru = build_whatsapp_reminder_url(phone="", shop_name="Арай", debt_amount=Decimal("500"), overdue_days=5, locale="ru")
    assert "задолженности" in t_ru and u_ru == ""

    async with get_session_factory()() as db:
        t, owner, _, _, c, _, _, _ = await _setup_fin_fixture(db)
        # Empty tenant aging
        assert await compute_ar_aging(db, tenant_id=uuid.uuid4()) == []

        # No credit settings -> allowed
        res0 = await evaluate_credit_control(db, tenant_id=t.id, customer_id=c.id, order_total=Decimal("100"))
        assert res0.allowed and not res0.requires_approval

        # Add overdue charge + non-payment credit so FIFO credit consumption runs
        await post_ledger_entry(
            db, tenant_id=t.id, customer_id=c.id,
            operation_type=LedgerOperationType.DELIVERY_CHARGE,
            amount_signed=Decimal("1000.00"), effective_date=date.today() - timedelta(days=20),
            due_date=date.today() - timedelta(days=15), reason="old charge",
        )
        await post_ledger_entry(
            db, tenant_id=t.id, customer_id=c.id,
            operation_type=LedgerOperationType.MANUAL_ADJUSTMENT_CREDIT,
            amount_signed=Decimal("-200.00"), effective_date=date.today(), reason="credit",
        )
        await db.commit()

        # Credit policies: REQUIRE_MANAGER_APPROVAL, WARN_ONLY, BLOCK_ORDER, and no-violation pass
        cs = CustomerCreditSettings(
            tenant_id=t.id, customer_id=c.id, credit_limit=Decimal("500.00"),
            payment_term_days=7, credit_policy=CreditPolicy.REQUIRE_MANAGER_APPROVAL.value,
        )
        db.add(cs)
        await db.commit()
        res_req = await evaluate_credit_control(db, tenant_id=t.id, customer_id=c.id, order_total=Decimal("100"))
        assert res_req.allowed and res_req.requires_approval

        cs.credit_policy = CreditPolicy.WARN_ONLY.value
        await db.commit()
        res_warn = await evaluate_credit_control(db, tenant_id=t.id, customer_id=c.id, order_total=Decimal("100"))
        assert res_warn.allowed and not res_warn.requires_approval and len(res_warn.violations) >= 1

        cs.credit_policy = CreditPolicy.BLOCK_ORDER.value
        await db.commit()
        res_blk = await evaluate_credit_control(db, tenant_id=t.id, customer_id=c.id, order_total=Decimal("100"))
        assert not res_blk.allowed

        cs.credit_limit = Decimal("999999.00")
        cs.credit_policy = CreditPolicy.WARN_ONLY.value
        await db.commit()
        res_ok = await evaluate_credit_control(db, tenant_id=t.id, customer_id=c.id, order_total=Decimal("10"))
        assert res_ok.allowed and not res_ok.violations

        # Overdue reminders generation
        notifs = await generate_overdue_reminders(db, tenant_id=t.id)
        assert len(notifs) == 1


@pytest.mark.asyncio
async def test_pricing_and_returns_complete_branch_coverage():
    # Pure pricing helpers
    assert compute_non_stacking_discount(
        items_subtotal=Decimal("0"), volume_tiers=[], fixed_discount_amount=Decimal("50"),
        discount_priority=DiscountPriority.BEST_SINGLE,
    ) == (Decimal("0.00"), "NONE")
    assert compute_non_stacking_discount(
        items_subtotal=Decimal("1000"), volume_tiers=[{"min_total": "500", "percent": "10"}],
        fixed_discount_amount=Decimal("50"), discount_priority=DiscountPriority.VOLUME_ONLY,
    ) == (Decimal("100.00"), "VOLUME_10%")
    assert compute_non_stacking_discount(
        items_subtotal=Decimal("1000"), volume_tiers=[{"min_total": "500", "percent": "10"}],
        fixed_discount_amount=Decimal("50"), discount_priority=DiscountPriority.FIXED_ONLY,
    ) == (Decimal("50.00"), "FIXED")
    assert compute_non_stacking_discount(
        items_subtotal=Decimal("1000"), volume_tiers=[], fixed_discount_amount=Decimal("50"),
        discount_priority=DiscountPriority.BEST_SINGLE,
    ) == (Decimal("50.00"), "FIXED")
    assert compute_non_stacking_discount(
        items_subtotal=Decimal("1000"), volume_tiers=[], fixed_discount_amount=Decimal("0"),
        discount_priority=DiscountPriority.BEST_SINGLE,
    ) == (Decimal("0.00"), "NONE")

    assert compute_delivery_fee(
        items_subtotal=Decimal("500"), delivery_fee_rule=Decimal("100"), free_delivery_threshold=None,
    ) == (Decimal("100.00"), None)
    assert compute_delivery_fee(
        items_subtotal=Decimal("1500"), delivery_fee_rule=Decimal("100"), free_delivery_threshold=Decimal("1000"),
    ) == (Decimal("0.00"), Decimal("0.00"))
    assert compute_delivery_fee(
        items_subtotal=Decimal("600"), delivery_fee_rule=Decimal("100"), free_delivery_threshold=Decimal("1000"),
    ) == (Decimal("100.00"), Decimal("400.00"))

    async with get_session_factory()() as db:
        t, owner, drv, grp, c, loc, p1, p2 = await _setup_fin_fixture(db)
        tid, oid, drv_id, gid, cid, loc_id, p1_id, p2_id = t.id, owner.id, drv.id, grp.id, c.id, loc.id, p1.id, p2.id

        # Qty validation errors (below min, invalid step)
        with pytest.raises(AppError):
            validate_product_qty_rules(p1, Decimal("1"))
        with pytest.raises(AppError):
            validate_product_qty_rules(p1, Decimal("3"))

        # Create price list, duplicate slug 409, missing product 404, update, upsert items, assign to group & customer
        pl = await create_price_list(
            db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
            payload=PriceListCreate(
                code="wholesale", name="Wholesale",
                delivery_fee=Decimal("500.00"), free_delivery_threshold=Decimal("5000.00"),
                volume_discount_tiers=[VolumeDiscountTier(min_total=Decimal("1000"), percent=Decimal("5"))],
                items=[PriceListItemInput(product_id=p1_id, unit_price=Decimal("180.00"))],
            ),
        )
        pl_id = pl.id
        with pytest.raises(AppError):
            await create_price_list(
                db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
                payload=PriceListCreate(code="wholesale", name="Dup"),
            )
        with pytest.raises(AppError):
            await create_price_list(
                db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
                payload=PriceListCreate(code="badp", name="BadP", items=[PriceListItemInput(product_id=uuid.uuid4(), unit_price=Decimal("10"))]),
            )

        assert len(await list_price_lists(db, tenant_id=tid)) == 1
        await update_price_list(
            db, tenant_id=tid, price_list_id=pl_id, actor_user_id=oid, actor_role=Role.OWNER.value,
            payload=PriceListUpdate(
                name="Wholesale v2", fixed_discount_amount=Decimal("20.00"),
                discount_priority=DiscountPriority.BEST_SINGLE,
                volume_discount_tiers=[VolumeDiscountTier(min_total=Decimal("500"), percent=Decimal("5"))],
            ),
        )
        await upsert_price_list_items(
            db, tenant_id=tid, price_list_id=pl_id, actor_user_id=oid, actor_role=Role.OWNER.value,
            items=[
                PriceListItemInput(product_id=p1_id, unit_price=Decimal("175.00")),
                PriceListItemInput(product_id=p2_id, unit_price=Decimal("280.00")),
            ],
        )
        await assign_price_list_to_group(
            db, tenant_id=tid, group_id=gid, price_list_id=pl_id,
            actor_user_id=oid, actor_role=Role.OWNER.value,
        )
        # Resolve context via group price list
        ctx_grp = await resolve_customer_pricing_context(db, tenant_id=tid, customer_id=cid)
        assert ctx_grp.prices_by_product[p1_id].price_source == PriceSource.GROUP_PRICE_LIST

        # Individual customer price upsert (insert + update + list + quote + delete)
        cp = await upsert_customer_price(
            db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
            payload=CustomerPriceUpsert(customer_id=cid, product_id=p1_id, unit_price=Decimal("160.00")),
        )
        cp_id = cp.id
        await upsert_customer_price(
            db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
            payload=CustomerPriceUpsert(customer_id=cid, product_id=p1_id, unit_price=Decimal("155.00")),
        )
        assert len(await list_customer_prices(db, tenant_id=tid, customer_id=cid)) == 1
        q = await create_customer_quote(
            db, tenant_id=tid, customer_id=cid,
            payload=QuoteRequest(items=[QuoteItemInput(product_id=p1_id, qty=Decimal("4"))]),
        )
        assert q.items[0].price_source == PriceSource.CUSTOMER_PRICE
        await delete_customer_price(
            db, tenant_id=tid, customer_price_id=cp_id, actor_user_id=oid, actor_role=Role.OWNER.value,
        )
        await assign_price_list_to_customer(
            db, tenant_id=tid, customer_id=cid, price_list_id=pl_id,
            actor_user_id=oid, actor_role=Role.OWNER.value,
        )

        # Returns: invalid type, missing delivery, missing delivery_item, invalid condition, list, reject, double reject
        with pytest.raises(AppError):
            await create_return(
                db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
                payload=ReturnCreateRequest(
                    delivery_id=uuid.uuid4(), return_type="INVALID", reason="test reason",
                    items=[ReturnItemCreate(delivery_item_id=uuid.uuid4(), returned_qty=Decimal("1"), condition=ReturnCondition.STALE.value)],
                ),
            )
        with pytest.raises(AppError):
            await create_return(
                db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
                payload=ReturnCreateRequest(
                    delivery_id=uuid.uuid4(), return_type=ReturnType.PRIOR_DELIVERY.value, reason="test reason",
                    items=[ReturnItemCreate(delivery_item_id=uuid.uuid4(), returned_qty=Decimal("1"), condition=ReturnCondition.STALE.value)],
                ),
            )

        order = Order(
            tenant_id=tid, customer_id=cid, customer_location_id=loc_id,
            order_number=f"ORD-{uuid.uuid4().hex[:6]}", status=OrderStatus.DELIVERED.value,
            payment_method="CASH", order_business_date=date.today(), production_date=date.today(),
            delivery_date=date.today(), pricing_version="v1", subtotal_amount=Decimal("400.00"),
            discount_amount=Decimal("0.00"), delivery_fee=Decimal("0.00"),
            total_amount=Decimal("400.00"), currency="KZT",
        )
        db.add(order)
        await db.flush()
        oi = OrderItem(
            tenant_id=tid, order_id=order.id, product_id=p2_id,
            product_sku_snapshot="P2", product_name_ru_snapshot="Нан 2", product_name_kk_snapshot="Нан 2",
            unit_snapshot=ProductUnit.PIECE.value, ordered_qty=Decimal("2"),
            unit_price=Decimal("200.00"), discount_amount=Decimal("0.00"),
            price_source=PriceSource.BASE_PRICE.value, line_total=Decimal("400.00"),
        )
        db.add(oi)
        await db.flush()
        disp = Dispatch(
            tenant_id=tid, dispatch_number=f"DSP-{uuid.uuid4().hex[:6]}",
            delivery_date=date.today(), driver_id=drv_id, status="COMPLETED",
        )
        db.add(disp)
        await db.flush()
        deliv = Delivery(
            tenant_id=tid, dispatch_id=disp.id, order_id=order.id, driver_id=drv_id,
            status="DELIVERED_FULL", delivered_subtotal=Decimal("400.00"),
            delivered_total=Decimal("400.00"),
        )
        db.add(deliv)
        await db.flush()
        di = DeliveryItem(
            tenant_id=tid, delivery_id=deliv.id, order_item_id=oi.id, product_id=p2_id,
            ordered_qty=Decimal("2"), delivered_qty=Decimal("2"),
            unit_price_snapshot=Decimal("200.00"), line_total=Decimal("400.00"),
        )
        db.add(di)
        await db.commit()
        deliv_id, di_id = deliv.id, di.id

        with pytest.raises(AppError):
            await create_return(
                db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
                payload=ReturnCreateRequest(
                    delivery_id=deliv_id, return_type=ReturnType.PRIOR_DELIVERY.value, reason="test reason",
                    items=[ReturnItemCreate(delivery_item_id=uuid.uuid4(), returned_qty=Decimal("1"), condition=ReturnCondition.STALE.value)],
                ),
            )
        with pytest.raises(AppError):
            await create_return(
                db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
                payload=ReturnCreateRequest(
                    delivery_id=deliv_id, return_type=ReturnType.PRIOR_DELIVERY.value, reason="test reason",
                    items=[ReturnItemCreate(delivery_item_id=di_id, returned_qty=Decimal("1"), condition="BAD_COND")],
                ),
            )

        ret = await create_return(
            db, tenant_id=tid, actor_user_id=oid, actor_role=Role.OWNER.value,
            payload=ReturnCreateRequest(
                delivery_id=deliv_id, return_type=ReturnType.PRIOR_DELIVERY.value, reason="Damaged",
                items=[ReturnItemCreate(delivery_item_id=di_id, returned_qty=Decimal("1"), condition=ReturnCondition.DAMAGED.value)],
            ),
        )
        assert len(await list_returns(db, tenant_id=tid, status_filter=ReturnStatus.PENDING.value, customer_id=cid)) == 1
        rej = await reject_return(
            db, tenant_id=tid, return_id=ret.id, actor_user_id=oid, actor_role=Role.OWNER.value, reason="Not our batch",
        )
        assert rej.status == ReturnStatus.REJECTED.value
        with pytest.raises(AppError):
            await reject_return(
                db, tenant_id=tid, return_id=ret.id, actor_user_id=oid, actor_role=Role.OWNER.value, reason="Again",
            )
        with pytest.raises(AppError):
            await reject_return(
                db, tenant_id=tid, return_id=uuid.uuid4(), actor_user_id=oid, actor_role=Role.OWNER.value, reason="404",
            )
        with pytest.raises(AppError):
            await approve_return(
                db, tenant_id=tid, return_id=uuid.uuid4(), actor_user_id=oid, actor_role=Role.OWNER.value,
            )
