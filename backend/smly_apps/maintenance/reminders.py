"""Dues reminders, on the days each society chose."""
import datetime as dt

from smly_apps.maintenance.models import Bill
from smly_apps.maintenance.notices import tell_payers
from smly_apps.organizations.dates import today
from smly_apps.organizations.models import Society
from smly_apps.organizations.settings_registry import effective_settings

OPEN = (Bill.Status.UNPAID, Bill.Status.PART_PAID)
TEXTS = {
    "before": "Bill {number} for flat {flat}: {money} is due on {due}",
    "due": "Bill {number} for flat {flat}: {money} is due today",
    "overdue": "Bill {number} for flat {flat}: {money} is overdue since {due}",
}


def _stage(days_late: int, before: int, repeat: int) -> str | None:
    if before and days_late == -before:
        return "before"
    if days_late == 0:
        return "due"
    if days_late > 0 and repeat and days_late % repeat == 0:
        return "overdue"
    return None


def remind(society: Society) -> None:
    """Call inside a transaction. Running it again the same day sends nothing new."""
    options = effective_settings(society.organization.settings, society.settings)
    if not options["due_reminders"]:
        return
    now = today(society)
    horizon = now + dt.timedelta(days=options["reminder_days_before"])
    bills = Bill.objects.filter(society=society, status__in=OPEN, due_date__lte=horizon)
    for bill in bills.select_related("flat", "society__organization").order_by("pk"):
        stage = _stage((now - bill.due_date).days, options["reminder_days_before"], options["reminder_repeat_days"])
        if stage and bill.due > 0:
            tell_payers(
                f"bill_reminder_{stage}", bill, TEXTS[stage], bill.due,
                dedupe=f"due:{bill.pk}:{now}", queue=False,
            )
