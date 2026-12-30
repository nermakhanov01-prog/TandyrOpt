from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.exports import build_csv, build_pdf, build_xlsx
from app.core.timeutil import local_day_start, tenant_today, tenant_tz
from app.domains.customers.models import Customer
from app.domains.dispatch.models import Delivery, DeliveryItem, Dispatch, Driver, Route
from app.domains.finance.ar_service import compute_ar_aging
from app.domains.finance.models import (
    CashCollection,
    CashCollectionStatus,
    FinancialLedgerEntry,
    Payment,
    PaymentStatus,
)
from app.domains.orders.models import Order, OrderStatus
from app.domains.production.models import ProductionPlan, ProductionPlanItem, ProductionPlanStatus
from app.domains.products.models import Product
from app.domains.returns.models import ReturnRecord, ReturnStatus

MAX_REPORT_ROWS = 10000
ZERO = Decimal("0.00")


def _q2(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


REPORT_CODES = (
    "owner_daily",
    "customers",
    "products",
    "routes",
    "drivers",
    "returns",
    "payments",
    "debt_aging",
    "reconciliation_act",
    "order_history",
)


async def _scalar(db: AsyncSession, stmt):
    return (await db.execute(stmt)).scalar_one()


async def get_owner_dashboard(
    db: AsyncSession, *, tenant_id: uuid.UUID, target_date: date | None = None
) -> dict:
    tz = await tenant_tz(db, tenant_id)
    d = target_date or await tenant_today(db, tenant_id)
    live_orders = (
        Order.tenant_id == tenant_id,
        Order.delivery_date == d,
        Order.status != OrderStatus.CANCELLED.value,
    )
    orders_count, ordered_value, ordered_cust = (
        await db.execute(
            select(func.count(Order.id), func.sum(Order.total_amount), func.count(func.distinct(Order.customer_id)))
            .where(*live_orders)
        )
    ).one()
    deliveries_count, delivered_value = (
        await db.execute(
            select(func.count(Delivery.id), func.sum(Delivery.delivered_total))
            .join(Order, Order.id == Delivery.order_id)
            .where(Delivery.tenant_id == tenant_id, Order.delivery_date == d)
        )
    ).one()
    collected = await _scalar(
        db,
        select(func.sum(Payment.amount)).where(
            Payment.tenant_id == tenant_id,
            Payment.status == PaymentStatus.CONFIRMED.value,
            Payment.payment_date == d,
        ),
    )
    pending_payments = await _scalar(
        db,
        select(func.count(Payment.id)).where(
            Payment.tenant_id == tenant_id, Payment.status == PaymentStatus.PENDING.value
        ),
    )
    aging_rows = await compute_ar_aging(db, tenant_id=tenant_id, as_of_date=d)
    cash = await _scalar(
        db,
        select(func.sum(CashCollection.amount)).where(
            CashCollection.tenant_id == tenant_id,
            CashCollection.status == CashCollectionStatus.WITH_DRIVER.value,
        ),
    )
    plan_row = (
        await db.execute(
            select(
                func.coalesce(func.sum(ProductionPlanItem.planned_qty), 0),
                func.coalesce(func.sum(ProductionPlanItem.good_qty), 0),
                func.coalesce(func.sum(ProductionPlanItem.defect_qty), 0),
            )
            .join(ProductionPlan, ProductionPlan.id == ProductionPlanItem.plan_id)
            .where(
                ProductionPlan.tenant_id == tenant_id,
                ProductionPlan.delivery_date == d,
                ProductionPlan.status != ProductionPlanStatus.SUPERSEDED.value,
            )
        )
    ).one()
    active_cust = await _scalar(
        db,
        select(func.count(Customer.id)).where(
            Customer.tenant_id == tenant_id, Customer.is_active.is_(True), Customer.archived_at.is_(None)
        ),
    )
    returns_value = await _scalar(
        db,
        select(func.sum(ReturnRecord.total_credit_amount)).where(
            ReturnRecord.tenant_id == tenant_id,
            ReturnRecord.status == ReturnStatus.APPROVED.value,
            ReturnRecord.approved_at >= local_day_start(d, tz),
            ReturnRecord.approved_at < local_day_start(d + timedelta(days=1), tz),
        ),
    )
    return {
        "date": d.isoformat(),
        "currency": "KZT",
        "orders_count": int(orders_count),
        "ordered_value": str(_q2(ordered_value)),
        "deliveries_count": int(deliveries_count),
        "delivered_value": str(_q2(delivered_value)),
        "collected_payments": str(_q2(collected)),
        "pending_payments_count": int(pending_payments),
        "approved_returns_value": str(_q2(returns_value)),
        "total_ar": str(_q2(sum((max(ZERO, r.balance) for r in aging_rows), ZERO))),
        "overdue_ar": str(_q2(sum((r.total_overdue for r in aging_rows), ZERO))),
        "customer_advances": str(_q2(sum((r.advance_balance for r in aging_rows), ZERO))),
        "cash_with_drivers": str(_q2(cash)),
        "production_planned_qty": str(Decimal(str(plan_row[0]))),
        "production_good_qty": str(Decimal(str(plan_row[1]))),
        "production_defect_qty": str(Decimal(str(plan_row[2]))),
        "missing_shops_count": max(0, int(active_cust) - int(ordered_cust)),
    }


def _report(code: str, title: str, columns: list[str], rows: list[dict], d_from: date, d_to: date) -> dict:
    return {
        "report_code": code,
        "title": title,
        "date_from": d_from.isoformat(),
        "date_to": d_to.isoformat(),
        "columns": columns,
        "rows": rows[:MAX_REPORT_ROWS],
        "truncated": len(rows) > MAX_REPORT_ROWS,
    }


async def run_report(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    report_code: str,
    date_from: date | None = None,
    date_to: date | None = None,
    customer_id: uuid.UUID | None = None,
    route_id: uuid.UUID | None = None,
    driver_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
) -> dict:
    if report_code not in REPORT_CODES:
        raise AppError("UNKNOWN_REPORT", status_code=404, detail=f"Unknown report: {report_code}")

    today = await tenant_today(db, tenant_id)
    tz = await tenant_tz(db, tenant_id)
    d_to = date_to or today
    d_from = date_from or d_to.replace(day=1)
    if d_from > d_to:
        raise AppError("VALIDATION_ERROR", status_code=422, detail="date_from is after date_to")
    if (d_to - d_from).days > 731:
        raise AppError("VALIDATION_ERROR", status_code=422, detail="Report period cannot exceed 2 years")
    ts_from = local_day_start(d_from, tz)
    ts_to = local_day_start(d_to + timedelta(days=1), tz)

    def out(title, cols, rows):
        return _report(report_code, title, cols, rows, d_from, d_to)

    order_filters = [Order.tenant_id == tenant_id, Order.delivery_date >= d_from, Order.delivery_date <= d_to]
    if customer_id:
        order_filters.append(Order.customer_id == customer_id)
    if route_id:
        order_filters.append(Order.route_id == route_id)

    async def shop_names() -> dict[uuid.UUID, str]:
        return dict((await db.execute(select(Customer.id, Customer.shop_name).where(Customer.tenant_id == tenant_id))).all())

    if report_code == "owner_daily":
        dash = await get_owner_dashboard(db, tenant_id=tenant_id, target_date=d_to)
        return _report(report_code, f"Owner Daily Summary ({d_to.isoformat()})", ["Metric", "Value"],
                       [{"Metric": k, "Value": str(v)} for k, v in dash.items()], d_to, d_to)

    if report_code == "customers":
        aging = await compute_ar_aging(db, tenant_id=tenant_id, customer_id=customer_id, as_of_date=d_to)
        sales = {
            cid: (cnt, total)
            for cid, cnt, total in (
                await db.execute(
                    select(Order.customer_id, func.count(Delivery.id), func.sum(Delivery.delivered_total))
                    .join(Delivery, Delivery.order_id == Order.id)
                    .where(*order_filters)
                    .group_by(Order.customer_id)
                )
            ).all()
        }
        rows = []
        for r in aging:
            if route_id and r.customer_id not in sales:
                continue
            cnt, total = sales.get(r.customer_id, (0, 0))
            rows.append({
                "shop_name": r.shop_name, "phone": r.phone, "deliveries_count": cnt,
                "sales_total": str(_q2(total)), "balance": str(r.balance),
                "total_overdue": str(r.total_overdue), "advance_balance": str(r.advance_balance),
                "max_days_overdue": r.max_days_overdue,
            })
        rows.sort(key=lambda x: Decimal(x["sales_total"]), reverse=True)
        return out("Customer Sales & Balance Report",
                   ["shop_name", "phone", "deliveries_count", "sales_total", "balance", "total_overdue",
                    "advance_balance", "max_days_overdue"], rows)

    if report_code == "products":
        stmt = (
            select(DeliveryItem)
            .join(Delivery, Delivery.id == DeliveryItem.delivery_id)
            .join(Order, Order.id == Delivery.order_id)
            .where(DeliveryItem.tenant_id == tenant_id, *order_filters)
        )
        if product_id:
            stmt = stmt.where(DeliveryItem.product_id == product_id)
        if driver_id:
            stmt = stmt.where(Delivery.driver_id == driver_id)
        agg: dict[uuid.UUID, dict] = {}
        for di in (await db.execute(stmt)).scalars():
            b = agg.setdefault(di.product_id, {"qty": Decimal("0"), "rev": ZERO, "cost": ZERO, "ok": True})
            b["qty"] += di.delivered_qty
            b["rev"] += di.line_total
            if di.cost_price_snapshot is None:
                b["ok"] = False
            else:
                b["cost"] += di.delivered_qty * di.cost_price_snapshot
        prods = {
            p.id: p
            for p in (await db.execute(select(Product).where(Product.tenant_id == tenant_id))).scalars()
        }
        rows = [
            {
                "sku": prods[pid].sku if pid in prods else str(pid),
                "product_name": prods[pid].name_ru if pid in prods else "",
                "delivered_qty": str(b["qty"]),
                "delivered_revenue": str(_q2(b["rev"])),
                "estimated_gross_margin": str(_q2(b["rev"] - b["cost"])) if b["ok"] else "N/A (missing cost snapshot)",
            }
            for pid, b in agg.items()
        ]
        return out("Products Performance & Gross Margin Report",
                   ["sku", "product_name", "delivered_qty", "delivered_revenue", "estimated_gross_margin"], rows)

    if report_code == "routes":
        rstmt = select(Route).where(Route.tenant_id == tenant_id).order_by(Route.code)
        if route_id:
            rstmt = rstmt.where(Route.id == route_id)
        stats = {
            rid: (cnt, total, delivered)
            for rid, cnt, total, delivered in (
                await db.execute(
                    select(Order.route_id, func.count(Order.id), func.sum(Order.total_amount),
                           func.sum(Delivery.delivered_total))
                    .outerjoin(Delivery, Delivery.order_id == Order.id)
                    .where(*order_filters, Order.status != OrderStatus.CANCELLED.value)
                    .group_by(Order.route_id)
                )
            ).all()
        }
        rows = []
        for rt in (await db.execute(rstmt)).scalars():
            cnt, total, delivered = stats.get(rt.id, (0, 0, 0))
            rows.append({"route_code": rt.code, "route_name": rt.name, "orders_count": cnt,
                         "ordered_total": str(_q2(total)), "delivered_total": str(_q2(delivered))})
        return out("Routes Report", ["route_code", "route_name", "orders_count", "ordered_total", "delivered_total"], rows)

    if report_code == "drivers":
        dstmt = select(Driver).where(Driver.tenant_id == tenant_id).order_by(Driver.full_name)
        if driver_id:
            dstmt = dstmt.where(Driver.id == driver_id)
        disp = dict((await db.execute(
            select(Dispatch.driver_id, func.count(Dispatch.id))
            .where(Dispatch.tenant_id == tenant_id, Dispatch.delivery_date.between(d_from, d_to))
            .group_by(Dispatch.driver_id)
        )).all())
        deliv = {
            k: (c, t)
            for k, c, t in (await db.execute(
                select(Delivery.driver_id, func.count(Delivery.id), func.sum(Delivery.delivered_total))
                .join(Order, Order.id == Delivery.order_id)
                .where(Delivery.tenant_id == tenant_id, *order_filters)
                .group_by(Delivery.driver_id)
            )).all()
        }
        collected = dict((await db.execute(
            select(CashCollection.driver_id, func.sum(CashCollection.amount))
            .where(CashCollection.tenant_id == tenant_id,
                   CashCollection.status != CashCollectionStatus.CANCELLED.value,
                   CashCollection.collected_at >= ts_from, CashCollection.collected_at < ts_to)
            .group_by(CashCollection.driver_id)
        )).all())
        held = dict((await db.execute(
            select(CashCollection.driver_id, func.sum(CashCollection.amount))
            .where(CashCollection.tenant_id == tenant_id,
                   CashCollection.status == CashCollectionStatus.WITH_DRIVER.value)
            .group_by(CashCollection.driver_id)
        )).all())
        rows = [
            {
                "driver_name": d.full_name, "phone": d.phone, "dispatches_count": disp.get(d.id, 0),
                "deliveries_count": deliv.get(d.id, (0, 0))[0],
                "delivered_total": str(_q2(deliv.get(d.id, (0, 0))[1])),
                "cash_collected": str(_q2(collected.get(d.id))),
                "cash_with_driver": str(_q2(held.get(d.id))),
            }
            for d in (await db.execute(dstmt)).scalars()
        ]
        return out("Drivers & Cash Custody Report",
                   ["driver_name", "phone", "dispatches_count", "deliveries_count", "delivered_total",
                    "cash_collected", "cash_with_driver"], rows)

    names = await shop_names() if report_code in ("returns", "payments", "order_history", "reconciliation_act") else {}

    if report_code == "returns":
        stmt = select(ReturnRecord).where(
            ReturnRecord.tenant_id == tenant_id, ReturnRecord.created_at >= ts_from, ReturnRecord.created_at < ts_to
        )
        if customer_id:
            stmt = stmt.where(ReturnRecord.customer_id == customer_id)
        rets = (await db.execute(stmt.order_by(ReturnRecord.created_at.desc()).limit(MAX_REPORT_ROWS + 1))).scalars()
        rows = [
            {"return_number": r.return_number, "shop_name": names.get(r.customer_id, ""), "return_type": r.return_type,
             "status": r.status, "reason": r.reason, "total_credit_amount": str(r.total_credit_amount),
             "created_at": r.created_at.astimezone(tz).strftime("%Y-%m-%d %H:%M")}
            for r in rets
        ]
        return out("Returns Analysis Report",
                   ["return_number", "shop_name", "return_type", "status", "reason", "total_credit_amount", "created_at"], rows)

    if report_code == "payments":
        stmt = select(Payment).where(Payment.tenant_id == tenant_id, Payment.payment_date.between(d_from, d_to))
        if customer_id:
            stmt = stmt.where(Payment.customer_id == customer_id)
        pays = (await db.execute(stmt.order_by(Payment.payment_date.desc()).limit(MAX_REPORT_ROWS + 1))).scalars()
        rows = [
            {"payment_number": p.payment_number, "shop_name": names.get(p.customer_id, ""),
             "payment_date": p.payment_date.isoformat(), "method": p.method, "status": p.status, "amount": str(p.amount)}
            for p in pays
        ]
        return out("Payments Register", ["payment_number", "shop_name", "payment_date", "method", "status", "amount"], rows)

    if report_code == "debt_aging":
        aging = await compute_ar_aging(db, tenant_id=tenant_id, customer_id=customer_id, as_of_date=d_to)
        cols = ["shop_name", "balance", "not_due", "overdue_1_7", "overdue_8_14", "overdue_15_30",
                "overdue_31_plus", "total_overdue"]
        rows = [{c: str(getattr(r, c)) for c in cols} for r in aging]
        return out(f"Debt & FIFO Aging Report ({d_to.isoformat()})", cols, rows)

    if report_code == "reconciliation_act":
        base = [FinancialLedgerEntry.tenant_id == tenant_id]
        if customer_id:
            base.append(FinancialLedgerEntry.customer_id == customer_id)
        opening = _q2(await _scalar(
            db, select(func.sum(FinancialLedgerEntry.amount_signed)).where(*base, FinancialLedgerEntry.effective_date < d_from)
        ))
        entries = (await db.execute(
            select(FinancialLedgerEntry)
            .where(*base, FinancialLedgerEntry.effective_date.between(d_from, d_to))
            .order_by(FinancialLedgerEntry.effective_date, FinancialLedgerEntry.created_at, FinancialLedgerEntry.entry_seq)
            .limit(MAX_REPORT_ROWS + 1)
        )).scalars().all()
        running = opening
        rows = [{"effective_date": d_from.isoformat(), "shop_name": names.get(customer_id, ""), "entry_seq": "",
                 "operation_type": "OPENING", "amount_signed": "", "balance_after": str(opening), "reason": ""}]
        for e in entries:
            running += e.amount_signed
            rows.append({"effective_date": e.effective_date.isoformat(), "shop_name": names.get(e.customer_id, ""),
                         "entry_seq": e.entry_seq, "operation_type": e.operation_type,
                         "amount_signed": str(e.amount_signed), "balance_after": str(_q2(running)), "reason": e.reason})
        rows.append({"effective_date": d_to.isoformat(), "shop_name": names.get(customer_id, ""), "entry_seq": "",
                     "operation_type": "CLOSING", "amount_signed": "", "balance_after": str(_q2(running)), "reason": ""})
        return out("Management Reconciliation Act (Ledger)",
                   ["effective_date", "shop_name", "entry_seq", "operation_type", "amount_signed", "balance_after", "reason"],
                   rows)

    orders = (await db.execute(
        select(Order).where(*order_filters)
        .order_by(Order.delivery_date.desc(), Order.created_at.desc()).limit(MAX_REPORT_ROWS + 1)
    )).scalars()
    rows = [
        {"order_number": o.order_number, "shop_name": names.get(o.customer_id, ""),
         "delivery_date": o.delivery_date.isoformat(), "status": o.status, "payment_status": o.payment_status,
         "payment_method": o.payment_method, "total_amount": str(o.total_amount), "revision_number": o.revision_number}
        for o in orders
    ]
    return out("Order History Report",
               ["order_number", "shop_name", "delivery_date", "status", "payment_status", "payment_method",
                "total_amount", "revision_number"], rows)


def _table(report: dict) -> list[list]:
    return [[r.get(c, "") for c in report["columns"]] for r in report["rows"]]


def export_report_xlsx(report: dict) -> bytes:
    return build_xlsx(report["columns"], _table(report), title=report["report_code"])


def export_report_csv(report: dict) -> bytes:
    return build_csv(report["columns"], _table(report))


def export_report_pdf(report: dict) -> bytes:
    rows = _table(report) or [["(no rows)"] + [""] * (len(report["columns"]) - 1)]
    return build_pdf(f"TandyrOpt — {report['title']}", report["columns"], rows,
                     subtitle=f"{report.get('date_from', '')} — {report.get('date_to', '')}", wide=True)
