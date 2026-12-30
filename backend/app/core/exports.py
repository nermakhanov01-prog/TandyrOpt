from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Sequence
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

import openpyxl
from openpyxl.styles import Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_FONT_DIR = Path(__file__).parent / "fonts"
FONT = "DejaVuSans"
FONT_BOLD = "DejaVuSans-Bold"
pdfmetrics.registerFont(TTFont(FONT, str(_FONT_DIR / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont(FONT_BOLD, str(_FONT_DIR / "DejaVuSans-Bold.ttf")))

_NUMERIC = re.compile(r"^-?\d+(\.\d+)?$")


def safe_cell(value):
    """Neutralize spreadsheet formula injection in text cells."""
    if isinstance(value, str) and value and value[0] in "=+-@\t\r" and not _NUMERIC.match(value):
        return "'" + value
    return value


def build_xlsx(headers: Sequence[str], rows: Iterable[Sequence], *, title: str = "Report") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\\/*?:\[\]]", "_", title)[:31] or "Report"
    ws.append([safe_cell(h) for h in headers])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append([safe_cell(v) for v in row])
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            if isinstance(cell.value, Decimal):
                cell.number_format = "#,##0.00"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_csv(headers: Sequence[str], rows: Iterable[Sequence]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([safe_cell(h) for h in headers])
    for row in rows:
        writer.writerow([safe_cell(v) for v in row])
    return buf.getvalue().encode("utf-8-sig")


def build_pdf(
    title: str,
    headers: Sequence[str],
    rows: Iterable[Sequence],
    *,
    subtitle: str | None = None,
    wide: bool = False,
    total_row: bool = False,
) -> bytes:
    buf = io.BytesIO()
    page = landscape(A4) if wide else A4
    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    h = ParagraphStyle("h", fontName=FONT_BOLD, fontSize=13, leading=17)
    body = ParagraphStyle("b", fontName=FONT, fontSize=9, leading=12)
    cell = ParagraphStyle("c", fontName=FONT, fontSize=7.5, leading=9.5)
    head = ParagraphStyle("hd", fontName=FONT_BOLD, fontSize=7.5, leading=9.5, textColor=colors.white)
    bold = ParagraphStyle("bd", fontName=FONT_BOLD, fontSize=7.5, leading=9.5)

    def p(v, st):
        return Paragraph(escape("" if v is None else str(v)), st)

    data = [[p(x, head) for x in headers]]
    rows = list(rows)
    for i, r in enumerate(rows):
        st = bold if total_row and i == len(rows) - 1 else cell
        data.append([p(x, st) for x in r])
    width = doc.width
    table = Table(data, colWidths=[width / max(len(headers), 1)] * len(headers), repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3B2618")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D6C7B2")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
    if total_row and rows:
        style.append(("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#FAF5EE")))
    table.setStyle(TableStyle(style))
    elements = [p(title, h), Spacer(1, 6)]
    if subtitle:
        elements += [p(subtitle, body), Spacer(1, 6)]
    elements.append(table)
    doc.build(elements)
    return buf.getvalue()
