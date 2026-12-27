from __future__ import annotations

import io
from datetime import date

import openpyxl
from openpyxl.styles import Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet

from app.domains.orders.schemas import AdminOrderResponse


def export_orders_xlsx(orders: list[AdminOrderResponse], *, title: str = "Orders") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title[:31]

    headers = [
        "Order #",
        "Delivery Date",
        "Production Date",
        "Shop Name",
        "Location",
        "Status",
        "Payment Status",
        "Payment Method",
        "Subtotal (KZT)",
        "Discount (KZT)",
        "Delivery Fee (KZT)",
        "Total (KZT)",
        "Post-Cutoff Modified",
        "Items Count",
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    for o in orders:
        ws.append(
            [
                o.order_number,
                o.delivery_date.isoformat(),
                o.production_date.isoformat(),
                o.shop_name,
                o.location_label or "",
                o.status.value if hasattr(o.status, "value") else str(o.status),
                o.payment_status.value if hasattr(o.payment_status, "value") else str(o.payment_status),
                o.payment_method,
                float(o.subtotal_amount),
                float(o.discount_amount),
                float(o.delivery_fee),
                float(o.total_amount),
                "YES" if o.is_post_cutoff_modified else "NO",
                len(o.items),
            ]
        )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_orders_pdf(
    orders: list[AdminOrderResponse],
    *,
    tenant_name: str,
    delivery_date: date | None = None,
) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    styles = getSampleStyleSheet()
    elements = []

    date_suffix = f" ({delivery_date.isoformat()})" if delivery_date else ""
    elements.append(Paragraph(f"TandyrOpt - {tenant_name} - Orders Export{date_suffix}", styles["Heading2"]))
    elements.append(Spacer(1, 10))

    rows = [
        [
            "Order #",
            "Delivery",
            "Status",
            "Pay Method",
            "Items",
            "Subtotal",
            "Discount",
            "Delivery Fee",
            "Total (KZT)",
        ]
    ]
    grand_total = 0.0
    for o in orders:
        total_f = float(o.total_amount)
        grand_total += total_f
        rows.append(
            [
                o.order_number,
                o.delivery_date.isoformat(),
                o.status.value if hasattr(o.status, "value") else str(o.status),
                o.payment_method,
                str(len(o.items)),
                f"{o.subtotal_amount}",
                f"{o.discount_amount}",
                f"{o.delivery_fee}",
                f"{o.total_amount}",
            ]
        )

    rows.append(["TOTAL", "", f"{len(orders)} orders", "", "", "", "", "", f"{grand_total:.2f}"])

    table = Table(rows, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3B2618")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D6C7B2")),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#FAF5EE")),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("ALIGN", (5, 1), (-1, -1), "RIGHT"),
            ]
        )
    )
    elements.append(table)
    doc.build(elements)
    return buf.getvalue()
