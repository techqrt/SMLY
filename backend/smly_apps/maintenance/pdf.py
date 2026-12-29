"""PDF bills and receipts. Amounts carry the currency code: the built-in fonts have no rupee sign."""
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from smly_apps.maintenance.models import Bill, BillPayment
from smly_apps.organizations.settings_registry import currency_of


def _render(title: str, facts: list, rows: list | None = None) -> bytes:
    styles = getSampleStyleSheet()
    out = BytesIO()
    story = [Paragraph(escape(title), styles["Title"])]
    story += [Paragraph(escape(fact), styles["Normal"]) for fact in facts]
    if rows:
        table = Table(rows, colWidths=[330, 150], repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                    ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.grey),
                ]
            )
        )
        story += [Spacer(1, 18), table]
    SimpleDocTemplate(out, pagesize=A4, title=title).build(story)
    return out.getvalue()


def bill_pdf(bill: Bill) -> bytes:
    code = currency_of(bill.society)
    rows = [["Item", f"Amount ({code})"]]
    for line in bill.lines.order_by("pk"):
        detail = f" ({line.quantity} x {line.rate})" if line.basis == "per_sqft" else ""
        rows.append([f"{line.description}{detail}", f"{line.amount:.2f}"])
    for penalty in bill.penalties.filter(removed_at__isnull=True).order_by("sequence"):
        rows.append([f"Late fee, {penalty.applied_on}", f"{penalty.amount:.2f}"])
    for adjustment in bill.adjustments.order_by("pk"):
        rows.append([f"{adjustment.get_kind_display()}: {adjustment.reason[:60]}", f"{adjustment.amount:.2f}"])
    rows.append(["Total", f"{bill.total:.2f}"])
    for payment in bill.payments.filter(reversed_at__isnull=True).order_by("paid_on", "pk"):
        net = payment.amount - payment.refunded_amount
        rows.append([f"Paid on {payment.paid_on}, {payment.get_method_display()}", f"-{net:.2f}"])
    due = 0 if bill.status == Bill.Status.CANCELLED else bill.due
    rows.append(["Amount due", f"{due:.2f}"])
    facts = [
        bill.society.name,
        f"Bill number: {bill.number}",
        f"Flat: {bill.flat.building.name} {bill.flat.number}",
        f"For: {bill.period:%B %Y}",
        f"Issued: {bill.issue_date}    Due: {bill.due_date}",
    ]
    title = "Maintenance bill (CANCELLED)" if bill.status == Bill.Status.CANCELLED else "Maintenance bill"
    return _render(title, facts, rows)


def receipt_pdf(payment: BillPayment) -> bytes:
    bill = payment.bill
    facts = [
        bill.society.name,
        f"Receipt number: {payment.pk}",
        f"Bill number: {bill.number}, {bill.period:%B %Y}",
        f"Flat: {bill.flat.building.name} {bill.flat.number}",
        f"Received on: {payment.paid_on}",
        f"Method: {payment.get_method_display()}    Reference: {payment.reference or '-'}",
        f"Amount: {currency_of(bill.society)} {payment.amount:.2f}",
    ]
    if payment.refunded_amount:
        facts.append(f"Refunded: {currency_of(bill.society)} {payment.refunded_amount:.2f}")
    title = "Payment receipt (REVERSED)" if payment.reversed_at else "Payment receipt"
    return _render(title, facts)
