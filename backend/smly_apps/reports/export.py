"""A report as CSV, Excel or PDF. `header` is the lines above the table, `rows` are its values."""
import csv
import datetime as dt
from decimal import Decimal
from io import BytesIO, StringIO
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from smly_apps.common.pdf import cell, fitted, style, table_font
from smly_apps.reports.catalog import Report

FORMULA_STARTS = ("=", "+", "-", "@")
PDF_SIZE = 8
PDF_CHUNK = 200


def shown(value) -> str:
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    return "" if value is None else str(value)


def safe(value):
    """Typed text must never run as a formula. Numbers stay numbers."""
    if not isinstance(value, str):
        return value
    value = ILLEGAL_CHARACTERS_RE.sub("", value)
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(FORMULA_STARTS):
        return f"'{value}"
    return value


def to_csv(report: Report, header: list, rows: list) -> bytes:
    out = StringIO()
    writer = csv.writer(out)
    writer.writerows([[safe(line)] for line in header])
    writer.writerows([safe(label), safe(value) if isinstance(value, str) else shown(value)]
                     for _, label, value in report.summary)
    writer.writerow([])
    writer.writerow([heading for _, heading, _ in report.columns])
    for row in rows:
        writer.writerow([safe(value) if isinstance(value, str) else shown(value) for value in row])
    # The byte order mark makes Excel read Hindi correctly.
    return out.getvalue().encode("utf-8-sig")


def to_excel(report: Report, header: list, rows: list) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "Report"
    for line in header:
        sheet.append([safe(line)])
    for _, label, value in report.summary:
        sheet.append([safe(label), safe(value)])
    sheet.append([])
    sheet.append([heading for _, heading, _ in report.columns])
    # `max_row` and `sheet[n]` scan every cell, so they are asked once and not per row.
    headings = sheet.max_row
    for row in rows:
        sheet.append([safe(value) for value in row])
    for heading in sheet[headings]:
        heading.font = Font(bold=True)
    for line in sheet.iter_rows(min_row=headings + 1):
        for written in line:
            if isinstance(written.value, (float, Decimal)):
                written.number_format = "0.00"
            elif isinstance(written.value, dt.date):
                written.number_format = "yyyy-mm-dd"
    for number, (_, _, weight) in enumerate(report.columns, start=1):
        sheet.column_dimensions[get_column_letter(number)].width = 10 * weight
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def to_pdf(report: Report, header: list, rows: list) -> bytes:
    out = BytesIO()
    page = landscape(A4)
    document = SimpleDocTemplate(out, pagesize=page, title=report.title, leftMargin=28, rightMargin=28)
    total = sum(weight for _, _, weight in report.columns)
    widths = [document.width * weight / total for _, _, weight in report.columns]
    normal = style("Normal")
    story = [Paragraph(escape(header[0]), style("Title"))]
    story += [Paragraph(escape(line), normal) for line in header[1:]]
    story += [Paragraph(escape(f"{label}: {shown(value)}"), normal) for _, label, value in report.summary]
    story.append(Spacer(1, 12))
    head = [cell(heading, width, PDF_SIZE, bold=True) for (_, heading, _), width in zip(report.columns, widths)]
    looks = TableStyle([*table_font(PDF_SIZE), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey)])
    # Tables are cut into pieces because one very long table is slow to lay out.
    for start in range(0, len(rows), PDF_CHUNK):
        body = [
            [cell(fitted(shown(value), width, PDF_SIZE), width, PDF_SIZE) for value, width in zip(row, widths)]
            for row in rows[start:start + PDF_CHUNK]
        ]
        story.append(Table([head, *body], colWidths=widths, repeatRows=1, style=looks))
    if not rows:
        story.append(Paragraph("No entries in this period.", normal))
    document.build(story)
    return out.getvalue()


FORMATS = {
    "csv": (to_csv, "csv", "text/csv; charset=utf-8"),
    "excel": (to_excel, "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "pdf": (to_pdf, "pdf", "application/pdf"),
}
