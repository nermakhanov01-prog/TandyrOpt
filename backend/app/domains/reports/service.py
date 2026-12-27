from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

import openpyxl
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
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


def _q2(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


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


async def get_owner_dashboard(
    db: AsyncSession, *, tenant_id: uuid.UUID, target_date: date | None = None
) -> dict:
    d = target_date or datetime.now(UTC).date()

    # 1. Ordered value (non-cancelled orders for target_date)
    ordered_row = (
        await db.execute(
            select(
                func.count(Order.id),
                func.coalesce(func.sum(Order.total_amount), 0),
            ).where(
                Order.tenant_id == tenant_id,
                Order.delivery_date == d,
                Order.status != OrderStatus.CANCELLED.value,
            )
        )
    ).one()
    orders_count = int(ordered_row[0])
    ordered_value = _q2(Decimal(str(ordered_row[1])))

    # 2. Delivered value (confirmed deliveries for orders with delivery_date == d)
    delivered_row = (
        await db.execute(
            select(
                func.count(Delivery.id),
                func.coalesce(func.sum(Delivery.delivered_total), 0),
            )
            .join(Order, Order.id == Delivery.order_id)
            .where(Delivery.tenant_id == tenant_id, Order.delivery_date == d)
        )
    ).one()
    deliveries_count = int(delivered_row[0])
    delivered_value = _q2(Decimal(str(delivered_row[1])))

    # 3. Collected payments (CONFIRMED payments on target_date)
    collected_payments = _q2(
        Decimal(
            str(
                (
                    await db.execute(
                        select(func.coalesce(func.sum(Payment.amount), 0)).where(
                            Payment.tenant_id == tenant_id,
                            Payment.status == PaymentStatus.CONFIRMED.value,
                            Payment.payment_date == d,
                        )
                    )
                ).scalar_one()
            )
        )
    )

    # 4. AR & Overdue AR (from immutable ledger)
    aging_rows = await compute_ar_aging(db, tenant_id=tenant_id, as_of_date=d)
    total_ar = _q2(sum((max(Decimal("0.00"), r.balance) for r in aging_rows), Decimal("0.00")))
    overdue_ar = _q2(sum((r.total_overdue for r in aging_rows), Decimal("0.00")))
    advances = _q2(sum((r.advance_balance for r in aging_rows), Decimal("0.00")))

    # 5. Cash with drivers (WITH_DRIVER)
    cash_with_drivers = _q2(
        Decimal(
            str(
                (
                    await db.execute(
                        select(func.coalesce(func.sum(CashCollection.amount), 0)).where(
                            CashCollection.tenant_id == tenant_id,
                            CashCollection.status == CashCollectionStatus.WITH_DRIVER.value,
                        )
                    )
                ).scalar_one()
            )
        )
    )

    # 6. Production Plan vs Actual for target_date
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

    # 7. Missing active shops count
    active_cust_count = int(
        (
            await db.execute(
                select(func.count(Customer.id)).where(
                    Customer.tenant_id == tenant_id, Customer.is_active.is_(True)
                )
            )
        ).scalar_one()
    )
    ordered_cust_count = int(
        (
            await db.execute(
                select(func.count(func.distinct(Order.customer_id))).where(
                    Order.tenant_id == tenant_id,
                    Order.delivery_date == d,
                    Order.status != OrderStatus.CANCELLED.value,
                )
            )
        ).scalar_one()
    )

    # 8. Approved returns on target_date
    approved_returns_value = _q2(
        Decimal(
            str(
                (
                    await db.execute(
                        select(func.coalesce(func.sum(ReturnRecord.total_credit_amount), 0)).where(
                            ReturnRecord.tenant_id == tenant_id,
                            ReturnRecord.status == ReturnStatus.APPROVED.value,
                        )
                    )
                ).scalar_one()
            )
        )
    )

    return {
        "date": d.isoformat(),
        "currency": "KZT",
        "orders_count": orders_count,
        "ordered_value": str(ordered_value),
        "deliveries_count": deliveries_count,
        "delivered_value": str(delivered_value),
        "collected_payments": str(collected_payments),
        "approved_returns_value": str(approved_returns_value),
        "total_ar": str(total_ar),
        "overdue_ar": str(overdue_ar),
        "customer_advances": str(advances),
        "cash_with_drivers": str(cash_with_drivers),
        "production_planned_qty": str(Decimal(str(plan_row[0]))),
        "production_good_qty": str(Decimal(str(plan_row[1]))),
        "production_defect_qty": str(Decimal(str(plan_row[2]))),
        "missing_shops_count": max(0, active_cust_count - ordered_cust_count),
    }


async def run_report(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    report_code: str,
    date_from: date | None = None,
    date_to: date | None = None,
    customer_id: uuid.UUID | None = None,
) -> dict:
    if report_code not in REPORT_CODES:
        raise AppError("UNKNOWN_REPORT", status_code=404, detail=f"Unknown report: {report_code}")

    today = datetime.now(UTC).date()
    d_from = date_from or date(today.year, today.month, 1)
    d_to = date_to or today

    if report_code == "owner_daily":
        dash = await get_owner_dashboard(db, tenant_id=tenant_id, target_date=d_to)
        return {
            "report_code": report_code,
            "title": f"Owner Daily Summary ({d_to.isoformat()})",
            "columns": ["Metric", "Value"],
            "rows": [{"Metric": k, "Value": str(v)} for k, v in dash.items()],
        }

    if report_code == "customers":
        aging = await compute_ar_aging(db, tenant_id=tenant_id, as_of_date=d_to)
        rows = [
            {
                "shop_name": r.shop_name,
                "phone": r.phone,
                "balance": str(r.balance),
                "total_overdue": str(r.total_overdue),
                "advance_balance": str(r.advance_balance),
                "max_days_overdue": r.max_days_overdue,
            }
            for r in aging
        ]
        return {
            "report_code": report_code,
            "title": "Customer Sales & Balance Report",
            "columns": ["shop_name", "phone", "balance", "total_overdue", "advance_balance", "max_days_overdue"],
            "rows": rows,
        }

    if report_code == "products":
        prods = {
            p.id: p
            for p in (
                await db.execute(select(Product).where(Product.tenant_id == tenant_id))
            ).scalars().all()
        }
        deliv_items = (
            await db.execute(
                select(DeliveryItem)
                .join(Delivery, Delivery.id == DeliveryItem.delivery_id)
                .join(Order, Order.id == Delivery.order_id)
                .where(
                    DeliveryItem.tenant_id == tenant_id,
                    Order.delivery_date >= d_from,
                    Order.delivery_date <= d_to,
                )
            )
        ).scalars().all()

        agg: dict[uuid.UUID, dict] = {}
        for di in deliv_items:
            bucket = agg.setdefault(
                di.product_id,
                {"qty": Decimal("0"), "rev": Decimal("0.00"), "cost": Decimal("0.00"), "has_all_cost": True},
            )
            bucket["qty"] += di.delivered_qty
            bucket["rev"] = _q2(bucket["rev"] + di.line_total)
            if di.cost_price_snapshot is None:
                bucket["has_all_cost"] = False
            else:
                bucket["cost"] = _q2(bucket["cost"] + di.delivered_qty * di.cost_price_snapshot)

        rows = []
        for pid, data in agg.items():
            p = prods.get(pid)
            margin = str(_q2(data["rev"] - data["cost"])) if data["has_all_cost"] else None
            rows.append(
                {
                    "sku": p.sku if p else str(pid),
                    "product_name": p.name_ru if p else "",
                    "delivered_qty": str(data["qty"]),
                    "delivered_revenue": str(data["rev"]),
                    "estimated_gross_margin": margin if margin is not None else "N/A (missing cost snapshot)",
                }
            )
        return {
            "report_code": report_code,
            "title": "Products Performance & Gross Margin Report",
            "columns": ["sku", "product_name", "delivered_qty", "delivered_revenue", "estimated_gross_margin"],
            "rows": rows,
        }

    if report_code == "routes":
        routes = (
            await db.execute(select(Route).where(Route.tenant_id == tenant_id))
        ).scalars().all()
        rows = []
        for rt in routes:
            cnt_sum = (
                await db.execute(
                    select(
                        func.count(Order.id),
                        func.coalesce(func.sum(Order.total_amount), 0),
                    ).where(
                        Order.tenant_id == tenant_id,
                        Order.route_id == rt.id,
                        Order.delivery_date >= d_from,
                        Order.delivery_date <= d_to,
                    )
                )
            ).one()
            rows.append(
                {
                    "route_code": rt.code,
                    "route_name": rt.name,
                    "orders_count": int(cnt_sum[0]),
                    "ordered_total": str(_q2(Decimal(str(cnt_sum[1])))),
                }
            )
        return {
            "report_code": report_code,
            "title": "Routes Report",
            "columns": ["route_code", "route_name", "orders_count", "ordered_total"],
            "rows": rows,
        }

    if report_code == "drivers":
        drivers = (
            await db.execute(select(Driver).where(Driver.tenant_id == tenant_id))
        ).scalars().all()
        rows = []
        for drv in drivers:
            d_cnt = int(
                (
                    await db.execute(
                        select(func.count(Delivery.id)).where(
                            Delivery.tenant_id == tenant_id, Delivery.driver_id == drv.id
                        )
                    )
                ).scalar_one()
            )
            cash_held = _q2(
                Decimal(
                    str(
                        (
                            await db.execute(
                                select(func.coalesce(func.sum(CashCollection.amount), 0)).where(
                                    CashCollection.tenant_id == tenant_id,
                                    CashCollection.driver_id == drv.id,
                                    CashCollection.status == CashCollectionStatus.WITH_DRIVER.value,
                                )
                            )
                        ).scalar_one()
                    )
                )
            )
            disp_cnt = int(
                (
                    await db.execute(
                        select(func.count(Dispatch.id)).where(
                            Dispatch.tenant_id == tenant_id, Dispatch.driver_id == drv.id
                        )
                    )
                ).scalar_one()
            )
            rows.append(
                {
                    "driver_name": drv.full_name,
                    "phone": drv.phone,
                    "dispatches_count": disp_cnt,
                    "deliveries_count": d_cnt,
                    "cash_with_driver": str(cash_held),
                }
            )
        return {
            "report_code": report_code,
            "title": "Drivers & Cash Custody Report",
            "columns": ["driver_name", "phone", "dispatches_count", "deliveries_count", "cash_with_driver"],
            "rows": rows,
        }

    if report_code == "returns":
        rets = (
            await db.execute(
                select(ReturnRecord)
                .where(ReturnRecord.tenant_id == tenant_id)
                .order_by(ReturnRecord.created_at.desc())
            )
        ).scalars().all()
        rows = [
            {
                "return_number": r.return_number,
                "return_type": r.return_type,
                "status": r.status,
                "reason": r.reason,
                "total_credit_amount": str(r.total_credit_amount),
                "created_at": r.created_at.isoformat(),
            }
            for r in rets
        ]
        return {
            "report_code": report_code,
            "title": "Returns Analysis Report",
            "columns": ["return_number", "return_type", "status", "reason", "total_credit_amount", "created_at"],
            "rows": rows,
        }

    if report_code == "payments":
        pays = (
            await db.execute(
                select(Payment)
                .where(
                    Payment.tenant_id == tenant_id,
                    Payment.payment_date >= d_from,
                    Payment.payment_date <= d_to,
                )
                .order_by(Payment.payment_date.desc())
            )
        ).scalars().all()
        rows = [
            {
                "payment_number": p.payment_number,
                "payment_date": p.payment_date.isoformat(),
                "method": p.method,
                "status": p.status,
                "amount": str(p.amount),
            }
            for p in pays
        ]
        return {
            "report_code": report_code,
            "title": "Payments Register",
            "columns": ["payment_number", "payment_date", "method", "status", "amount"],
            "rows": rows,
        }

    if report_code == "debt_aging":
        aging = await compute_ar_aging(db, tenant_id=tenant_id, as_of_date=d_to)
        rows = [
            {
                "shop_name": r.shop_name,
                "balance": str(r.balance),
                "not_due": str(r.not_due),
                "overdue_1_7": str(r.overdue_1_7),
                "overdue_8_14": str(r.overdue_8_14),
                "overdue_15_30": str(r.overdue_15_30),
                "overdue_31_plus": str(r.overdue_31_plus),
                "total_overdue": str(r.total_overdue),
            }
            for r in aging
        ]
        return {
            "report_code": report_code,
            "title": f"Debt & FIFO Aging Report ({d_to.isoformat()})",
            "columns": [
                "shop_name",
                "balance",
                "not_due",
                "overdue_1_7",
                "overdue_8_14",
                "overdue_15_30",
                "overdue_31_plus",
                "total_overdue",
            ],
            "rows": rows,
        }

    if report_code == "reconciliation_act":
        stmt = select(FinancialLedgerEntry).where(
            FinancialLedgerEntry.tenant_id == tenant_id,
            FinancialLedgerEntry.effective_date >= d_from,
            FinancialLedgerEntry.effective_date <= d_to,
        )
        if customer_id is not None:
            stmt = stmt.where(FinancialLedgerEntry.customer_id == customer_id)
        entries = (
            await db.execute(
                stmt.order_by(
                    FinancialLedgerEntry.effective_date.asc(), FinancialLedgerEntry.entry_seq.asc()
                )
            )
        ).scalars().all()
        rows = [
            {
                "effective_date": e.effective_date.isoformat(),
                "entry_seq": e.entry_seq,
                "operation_type": e.operation_type,
                "amount_signed": str(e.amount_signed),
                "balance_after": str(e.balance_after),
                "reason": e.reason,
            }
            for e in entries
        ]
        return {
            "report_code": report_code,
            "title": "Management Reconciliation Act (Ledger)",
            "columns": ["effective_date", "entry_seq", "operation_type", "amount_signed", "balance_after", "reason"],
            "rows": rows,
        }

    # order_history
    orders = (
        await db.execute(
            select(Order)
            .where(
                Order.tenant_id == tenant_id,
                Order.delivery_date >= d_from,
                Order.delivery_date <= d_to,
            )
            .order_by(Order.delivery_date.desc(), Order.created_at.desc())
        )
    ).scalars().all()
    rows = [
        {
            "order_number": o.order_number,
            "delivery_date": o.delivery_date.isoformat(),
            "status": o.status,
            "payment_method": o.payment_method,
            "total_amount": str(o.total_amount),
            "revision_number": o.revision_number,
        }
        for o in orders
    ]
    return {
        "report_code": report_code,
        "title": "Order History Report",
        "columns": ["order_number", "delivery_date", "status", "payment_method", "total_amount", "revision_number"],
        "rows": rows,
    }


def export_report_xlsx(report: dict) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = report["report_code"][:31]
    cols = report["columns"]
    ws.append(cols)
    for r in report["rows"]:
        ws.append([r.get(c, "") for c in cols])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_report_csv(report: dict) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=report["columns"])
    writer.writeheader()
    for r in report["rows"]:
        writer.writerow({c: r.get(c, "") for c in report["columns"]})
    return buf.getvalue().encode("utf-8")


def export_report_pdf(report: dict) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4))
    styles = getSampleStyleSheet()
    cols = report["columns"]
    elements = [Paragraph(f"TandyrOpt — {report['title']}", styles["Heading2"]), Spacer(1, 10)]
    data = [cols] + [[str(r.get(c, ""))[:40] for c in cols] for r in report["rows"]]
    if len(data) == 1:
        data.append(["(no rows)"] + [""] * (len(cols) - 1))
    t = Table(data, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#78350F")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(t)
    doc.build(elements)
    return buf.getvalue()
