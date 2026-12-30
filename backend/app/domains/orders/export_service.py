from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.core.exports import build_pdf, build_xlsx
from app.domains.orders.schemas import AdminOrderResponse


def _v(x) -> str:
    return x.value if hasattr(x, "value") else str(x)


def export_orders_xlsx(orders: list[AdminOrderResponse], *, title: str = "Orders") -> bytes:
    headers = [
        "Order #", "Delivery Date", "Production Date", "Shop Name", "Location", "Status",
        "Payment Status", "Payment Method", "Subtotal (KZT)", "Discount (KZT)",
        "Delivery Fee (KZT)", "Total (KZT)", "Post-Cutoff Modified", "Items Count",
    ]
    rows = [
        [
            o.order_number, o.delivery_date.isoformat(), o.production_date.isoformat(), o.shop_name,
            o.location_label or "", _v(o.status), _v(o.payment_status), o.payment_method,
            o.subtotal_amount, o.discount_amount, o.delivery_fee, o.total_amount,
            "YES" if o.is_post_cutoff_modified else "NO", len(o.items),
        ]
        for o in orders
    ]
    return build_xlsx(headers, rows, title=title)


def export_orders_pdf(
    orders: list[AdminOrderResponse],
    *,
    tenant_name: str,
    delivery_date: date | None = None,
) -> bytes:
    date_suffix = f" ({delivery_date.isoformat()})" if delivery_date else ""
    headers = ["Order #", "Shop", "Delivery", "Status", "Pay Method", "Items",
               "Subtotal", "Discount", "Delivery Fee", "Total (KZT)"]
    rows = [
        [o.order_number, o.shop_name, o.delivery_date.isoformat(), _v(o.status), o.payment_method,
         len(o.items), o.subtotal_amount, o.discount_amount, o.delivery_fee, o.total_amount]
        for o in orders
    ]
    grand_total = sum((o.total_amount for o in orders), Decimal("0.00"))
    rows.append(["TOTAL", "", "", f"{len(orders)} orders", "", "", "", "", "", f"{grand_total:.2f}"])
    return build_pdf(f"TandyrOpt - {tenant_name} - Orders{date_suffix}", headers, rows, wide=True, total_row=True)
