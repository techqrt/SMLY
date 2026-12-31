"""Whether a work order's budget needs someone to approve it."""
from decimal import Decimal

from django.db.models import Sum

from smly_apps.organizations.settings_registry import effective_settings
from smly_apps.work_orders.models import WorkOrder

Status = WorkOrder.Status


def limit_of(society) -> Decimal | None:
    value = effective_settings(society.organization.settings, society.settings)["work_approval_limit"]
    return None if value is None else Decimal(value)


def needs_approval(order: WorkOrder) -> bool:
    if order.approved_budget is not None and order.budget <= order.approved_budget:
        return False
    limit = limit_of(order.society)
    return limit is None or order.budget + _others_on_the_complaint(order) > limit


def _others_on_the_complaint(order: WorkOrder) -> Decimal:
    """So one job cannot pass the limit by being split into several orders."""
    if not order.complaint_id:
        return Decimal(0)
    others = WorkOrder.objects.filter(complaint_id=order.complaint_id).exclude(
        status__in=(Status.CANCELLED, Status.REJECTED)
    )
    if order.pk:
        others = others.exclude(pk=order.pk)
    return others.aggregate(total=Sum("budget"))["total"] or Decimal(0)


def resume(order: WorkOrder) -> str:
    """Where an order stands once nothing holds it back."""
    if order.started_at:
        return Status.IN_PROGRESS
    if order.assigned_staff_id or order.assigned_provider_id:
        return Status.ASSIGNED
    return Status.APPROVED


def settle(order: WorkOrder) -> None:
    """After a new budget: held for approval, or let through."""
    if needs_approval(order):
        # `approved_by` still says who let the earlier amount through.
        order.status = Status.PENDING_APPROVAL
        return
    order.status = resume(order)
    if order.approved_budget is None or order.budget > order.approved_budget:
        order.approved_budget = order.budget
