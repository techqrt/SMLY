"""How online money is recorded. Verify, webhook and reconciliation all come through here.

Locks are taken in one order: bill, then transaction, then fund.
"""
import datetime as dt
import hashlib
import re
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from smly_apps.audit.writer import record_audit
from smly_apps.finance.fees import book_pending_fees
from smly_apps.finance.ledger import post
from smly_apps.finance.models import Fund, LedgerEntry
from smly_apps.maintenance.notices import payment_received
from smly_apps.maintenance.billing import apply_late_fees
from smly_apps.maintenance.models import Bill, BillPayment
from smly_apps.organizations.dates import today, zone_of
from smly_apps.payments.errors import GatewayRejected, GatewayUnavailable
from smly_apps.payments.gateway import gateway_for
from smly_apps.payments.models import GatewayTransaction, Refund
from smly_apps.payments.notices import tell

Status = GatewayTransaction.Status
RECORDED = (Status.PAID, Status.UNAPPLIED)
GATEWAY_ID = re.compile(r"[A-Za-z0-9_]{1,60}")
MAX_PAISE = 10**11


def gateway_id(value) -> str:
    """The id, or "" for anything Razorpay would not send."""
    return value if isinstance(value, str) and GATEWAY_ID.fullmatch(value) else ""


def whole(value, least: int = 0, most: int = MAX_PAISE) -> bool:
    return type(value) is int and least <= value <= most


def readable(payment: dict) -> bool:
    """Whether a payment can be acted on. Checked because a wrong shape must not become a 500."""
    if not gateway_id(payment.get("id")) or not isinstance(payment.get("status"), str):
        return False
    if payment["status"] != "captured":
        return True
    created = payment.get("created_at")
    return (
        whole(payment.get("amount"), 1)
        and isinstance(payment.get("currency"), str)
        and (created is None or whole(created, 10**9, 4_200_000_000))
    )


def rupees(paise: int) -> Decimal:
    return (Decimal(int(paise)) / 100).quantize(Decimal("0.01"))


def paise(amount: Decimal) -> int:
    return int(amount * 100)


def _lock_bill(bill_id: int) -> Bill:
    return (
        Bill.objects.select_for_update(of=("self",), no_key=True)
        .select_related("society__organization")
        .get(pk=bill_id)
    )


def _lock_transaction(pk: int) -> GatewayTransaction:
    return GatewayTransaction.objects.select_for_update(no_key=True).get(pk=pk)


def _lock_fund(pk: int) -> Fund:
    return Fund.objects.select_for_update(no_key=True).select_related("society").get(pk=pk)


def _audit(action: str, row, actor, values: dict) -> None:
    record_audit(
        action=action, entity=row, actor=actor, new_values=values,
        organization_id=row.organization_id, society_id=row.society_id,
    )


def settle(transaction_id: int, payment: dict) -> GatewayTransaction:
    """Takes what Razorpay says about a payment of this order and records it at most once."""
    found = GatewayTransaction.objects.get(pk=transaction_id)
    if payment.get("order_id") != found.order_id or not readable(payment):
        return found
    with transaction.atomic():
        bill = _lock_bill(found.bill_id)
        row = _lock_transaction(found.pk)
        known = GatewayTransaction.objects.filter(payment_id=payment["id"]).first()
        if known and known.status in RECORDED:
            return known
        state = payment.get("status")
        if state == "failed":
            if row.status == Status.CREATED:
                row.status = Status.FAILED
                row.issue = "The payment failed"
                row.save(update_fields=["status", "issue", "updated_at"])
            return row
        if state == "refunded" and payment.get("captured") and row.status not in RECORDED:
            row.issue = "Refunded at Razorpay before it was recorded here"
            row.save(update_fields=["issue", "updated_at"])
            return row
        if state != "captured":
            return row
        if row.status in RECORDED:
            # A second payment of the same order gets a row of its own.
            row = GatewayTransaction(
                society=row.society, account=row.account, bill=bill, payer=row.payer,
                amount=row.amount, order_id=row.order_id,
            )
        _record(bill, row, payment)
    return row


def _record(bill: Bill, row: GatewayTransaction, payment: dict) -> None:
    """Call with the bill locked. Puts captured money on the bill, or holds it as unapplied."""
    amount = rupees(payment["amount"])
    expected, row.amount, row.payment_id = row.amount, amount, payment["id"]
    fund = _lock_fund(bill.fund_id)
    problem = ""
    if payment.get("currency") != "INR" or amount != expected:
        problem = "The amount paid is not the amount asked for"
    elif bill.status == Bill.Status.CANCELLED:
        problem = "The bill was cancelled"
    elif amount > bill.due:
        problem = "The bill was already paid"
    elif not fund.is_active:
        problem = "The fund is deactivated"
    if problem:
        row.status, row.unapplied_amount, row.issue = Status.UNAPPLIED, amount, problem
        row.save()
        _audit("online_payment_unapplied", row, row.payer, {"amount": amount, "why": problem})
        text = "{money} paid for bill {number}, flat {flat}, is not on the bill and waits to be refunded. " + problem
        tell("payment_unapplied", row, text, amount, dedupe=f"payment-unapplied:{row.pk}")
        return
    now = today(bill.society)
    paid_on = now
    if payment.get("created_at"):
        paid_on = min(now, dt.datetime.fromtimestamp(payment["created_at"], zone_of(bill.society)).date())
    entry = post(fund, amount, LedgerEntry.Type.BILL_PAYMENT, paid_on, row.payer, f"Bill {bill.number}, online")
    row.bill_payment = BillPayment.objects.create(
        society=bill.society, bill=bill, amount=amount, paid_on=paid_on, method=BillPayment.Method.ONLINE,
        reference=payment["id"], ledger_entry=entry, idempotency_key=f"rzp:{payment['id']}",
        request_hash=hashlib.sha256(payment["id"].encode()).hexdigest(),
    )
    row.status, row.issue = Status.PAID, ""
    row.save()
    bill.paid_total += amount
    _audit("online_payment_recorded", row, row.payer, {"bill_id": bill.pk, "amount": amount})
    apply_late_fees(bill, now, row.payer)
    payment_received(bill, amount)


def refunded_total(row: GatewayTransaction) -> Decimal:
    found = row.refunds.exclude(status=Refund.Status.FAILED).aggregate(total=Sum("amount"))["total"]
    return found or Decimal("0.00")


def refundable(row: GatewayTransaction) -> Decimal:
    """Unapplied money is returned first; after that, what is on the bill."""
    if row.unapplied_amount > 0:
        return row.unapplied_amount
    if row.bill_payment_id:
        return row.bill_payment.amount - row.bill_payment.refunded_amount
    return Decimal("0.00")


def finish_refund(refund_id: int, status: str, gateway_refund_id: str = "") -> Refund:
    """Moves a pending refund on. A failed one puts the money back where it was."""
    found = Refund.objects.select_related("transaction").get(pk=refund_id)
    with transaction.atomic():
        bill = _lock_bill(found.transaction.bill_id)
        row = _lock_transaction(found.transaction_id)
        refund = Refund.objects.select_related("ledger_entry").get(pk=refund_id)
        if gateway_refund_id and not refund.refund_id:
            refund.refund_id = gateway_refund_id
        if refund.status != Refund.Status.PENDING or status not in ("processed", "failed"):
            refund.save(update_fields=["refund_id", "updated_at"])
            return refund
        refund.status = status
        refund.save(update_fields=["refund_id", "status", "updated_at"])
        _audit(f"refund_{status}", refund, None, {"amount": refund.amount})
        if status == "failed":
            _give_back(bill, row, refund)
            tell("payment_refund_failed", row, "The {money} refund for bill {number}, flat {flat}, failed", refund.amount)
    return refund


def _give_back(bill: Bill, row: GatewayTransaction, refund: Refund) -> None:
    fits = bill.status != Bill.Status.CANCELLED and refund.amount <= bill.due
    if not refund.from_unapplied and fits:
        fund = _lock_fund(bill.fund_id)
        post(
            fund, refund.amount, LedgerEntry.Type.REVERSAL, today(bill.society), refund.requested_by,
            "Refund failed", reverses=refund.ledger_entry,
        )
        payment = row.bill_payment
        payment.refunded_amount -= refund.amount
        payment.save(update_fields=["refunded_amount", "updated_at"])
        bill.paid_total += refund.amount
        apply_late_fees(bill, today(bill.society))
    else:
        # The bill no longer needs it, so it is held outside the ledger until refunded again.
        row.unapplied_amount += refund.amount
        row.issue = "A refund failed; the money is held"
        row.save(update_fields=["unapplied_amount", "issue", "updated_at"])


def send_refund(refund_id: int) -> Refund:
    """Asks Razorpay, or asks again with the same key. Called outside any transaction."""
    refund = Refund.objects.select_related("transaction__account").get(pk=refund_id)
    if refund.status != Refund.Status.PENDING:
        return refund
    gateway = gateway_for(refund.transaction.account)
    try:
        if refund.refund_id:
            answer = gateway.fetch_refund(refund.refund_id)
        else:
            answer = gateway.create_refund(
                refund.transaction.payment_id, paise(refund.amount), f"smly-refund-{refund.pk:08d}",
                {"smly_refund": str(refund.pk)},
            )
    except GatewayRejected:
        if refund.refund_id:
            return refund
        return finish_refund(refund.pk, "failed")
    except GatewayUnavailable:
        return refund
    return finish_refund(refund.pk, answer.get("status", ""), answer.get("id", ""))


def recheck(row: GatewayTransaction) -> GatewayTransaction:
    """Asks Razorpay what became of an order and of this transaction's pending refunds."""
    if row.order_id:
        for payment in gateway_for(row.account).order_payments(row.order_id):
            settle(row.pk, payment)
    for refund_id in list(row.refunds.filter(status=Refund.Status.PENDING).values_list("pk", flat=True)):
        send_refund(refund_id)
    return GatewayTransaction.objects.get(pk=row.pk)


def reconcile_settlements(account, year: int, month: int) -> dict:
    """Fills in fee, tax and bank reference from the settlement report and lists what does not match."""
    result = {"matched": 0, "differences": []}
    gateway = gateway_for(account)
    for item in gateway.settlements(year, month):
        if not isinstance(item, dict) or item.get("type") != "payment":
            continue
        payment_id, order_id = gateway_id(item.get("entity_id")), gateway_id(item.get("order_id"))
        if not payment_id or not all(whole(item.get(name) or 0) for name in ("amount", "fee", "tax")):
            result["differences"].append({"paymentId": payment_id, "problem": "Unreadable report row"})
            continue
        rows = GatewayTransaction.objects.filter(account=account)
        row = rows.filter(payment_id=payment_id).first()
        if row is None and order_id:
            ordered = rows.filter(order_id=order_id).first()
            if ordered:
                # A payment both the browser and the webhook failed to report.
                try:
                    settle(ordered.pk, gateway.fetch_payment(payment_id))
                except GatewayRejected:
                    pass
                row = rows.filter(payment_id=payment_id).first()
        if row is None:
            result["differences"].append({"paymentId": payment_id, "problem": "Not known here"})
            continue
        with transaction.atomic():
            row = _lock_transaction(row.pk)
            row.settlement_id = gateway_id(item.get("settlement_id"))
            row.settlement_utr = str(item.get("settlement_utr") or "").replace("\x00", "")[:80]
            row.fee, row.tax = rupees(item.get("fee") or 0), rupees(item.get("tax") or 0)
            if rupees(item.get("amount") or 0) != row.amount:
                row.issue = "The settled amount differs"
                result["differences"].append({"paymentId": payment_id, "problem": row.issue})
            row.save(update_fields=["settlement_id", "settlement_utr", "fee", "tax", "issue", "updated_at"])
        result["matched"] += 1
    # Also retries fees that the fund could not cover before.
    book_pending_fees(account.society)
    return result


def open_since(days: int = 6):
    """Orders that may still be paid: Razorpay can confirm a payment days late."""
    return GatewayTransaction.objects.filter(
        status__in=(Status.CREATED, Status.FAILED), created_at__gte=timezone.now() - dt.timedelta(days=days)
    ).exclude(order_id="")
