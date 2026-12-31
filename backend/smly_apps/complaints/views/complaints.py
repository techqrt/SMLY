"""Raised, assigned, worked on, reviewed by an admin, then rated by whoever raised it."""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Case, IntegerField, Max, When
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import Throttled

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.names import known_as
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.complaints.access import (
    admins_of,
    assigned_to,
    full_societies,
    managed_societies,
    resident_societies,
    visible_complaints,
)
from smly_apps.complaints.models import Complaint, ComplaintCategory, ComplaintEvent
from smly_apps.complaints.views.common import announce, assignee_user, record, rows
from smly_apps.service_providers.models import ServiceProvider
from smly_apps.staff.models import Staff
from smly_apps.units.models import Flat
from smly_apps.units.views.common import lock_society
from smly_apps.notifications.events import publish
from smly_apps.visitors.access import viewer_occupancies
from smly_apps.visitors.views.common import request_digest
from smly_apps.work_orders.views.common import complaint_closed

Status = Complaint.Status
OPEN = (Status.PENDING, Status.ASSIGNED, Status.IN_PROGRESS, Status.IN_REVIEW)
WITH_WORKER = (Status.ASSIGNED, Status.IN_PROGRESS, Status.IN_REVIEW)
EVENT_COLUMNS = {"action": "action", "note": "note", "created_at": "createdAt"}
# Notes residents may read; the rest is between the admin and whoever does the work.
PUBLIC_NOTES = ("rejected", "reopened")


class ComplaintView:
    data_get = "Data fetched successfully"
    data_create = "Complaint registered"
    data_update = "Complaint updated successfully"
    data_cancel = "Complaint cancelled"
    data_assign = "Complaint assigned"
    data_reject = "Complaint rejected"
    data_start = "Work started"
    data_complete = "Work finished"
    data_confirm = "Completion confirmed"
    data_send_back = "Sent back for more work"
    data_reopen = "Complaint reopened"
    data_feedback = "Feedback saved"
    data_repeat = "This complaint was already registered"
    data_hide = "Complaint hidden from other residents"
    data_unhide = "Complaint shown to other residents again"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user, only=None):
        queryset = visible_complaints(scope, user)
        if only == "raised":
            queryset = queryset.filter(raised_by=user)
        elif only == "assigned":
            queryset = queryset.filter(assigned_to(scope, user))
        ranks = [When(priority=value, then=rank) for rank, value in enumerate(Complaint.Priority.values)]
        queryset = queryset.annotate(priority_rank=Case(*ranks, output_field=IntegerField()))
        queryset = apply_list_params(
            queryset.order_by("-created_at", "-pk"), params,
            search_fields=("title", "description", "place", "flat__number"),
        )
        ids, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": rows(ids, scope, user, params.values), **meta})

    def get_extract(self, scope: TenantScope, user, complaint_id: int):
        self._seen(scope, user, complaint_id)
        return success_response(self.data_get, rows([complaint_id], scope, user)[0])

    def history_extract(self, params: GetAll, scope: TenantScope, user, complaint_id: int):
        complaint = self._seen(scope, user, complaint_id)
        contact = complaint.society_id in full_societies(scope) or (
            Complaint.objects.filter(assigned_to(scope, user), pk=complaint.pk).exists()
        )
        columns = {**EVENT_COLUMNS, "by_id": "by"} if contact else EVENT_COLUMNS
        queryset = ComplaintEvent.objects.filter(complaint=complaint).order_by("pk")
        found, meta = paginate(queryset.values(*columns), params)
        if contact:
            people = known_as(complaint.society_id, [r["by_id"] for r in found])
            found = [{**r, "by_id": people[r["by_id"]][0]} for r in found]
        else:
            found = [{**r, "note": r["note"] if r["action"] in PUBLIC_NOTES else ""} for r in found]
        return success_response(self.data_get, {"data": map_rows(found, columns, params.values), **meta})

    def create_extract(self, params, key: str, scope: TenantScope, actor):
        manages = params.society_id in managed_societies(scope)
        if not manages:
            homes = viewer_occupancies(actor, scope.society_ids).filter(society_id=params.society_id)
            if params.flat_id:
                homes = homes.filter(flat_id=params.flat_id)
            if not homes.exists():
                raise Http404
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            if params.flat_id and not Flat.objects.filter(pk=params.flat_id, society=society, is_active=True).exists():
                raise Http404
            digest = request_digest(key, params)
            if key:
                earlier = Complaint.objects.filter(society=society, raised_by=actor, idempotency_key=key).first()
                if earlier:
                    if earlier.request_hash != digest:
                        raise Conflict(Constants.complaint_key_reused)
                    return self._answer(self.data_repeat, earlier, scope, actor)
            day_ago = timezone.now() - timedelta(days=1)
            raised = Complaint.objects.filter(society=society, raised_by=actor, created_at__gte=day_ago)
            if not manages and raised.count() >= settings.COMPLAINT_MAX_PER_DAY:
                raise Throttled(detail=Constants.complaint_too_many)
            self._check_category(society.pk, params.category_id)
            number = (Complaint.objects.filter(society=society).aggregate(last=Max("number"))["last"] or 0) + 1
            complaint = Complaint.objects.create(
                society=society, number=number, raised_by=actor, category_id=params.category_id,
                flat_id=params.flat_id, title=params.title, description=params.description,
                place=params.place, priority=params.priority, idempotency_key=key,
                request_hash=digest if key else "",
            )
            record(complaint, "raised", actor)
            announce("complaint_raised", complaint, admins_of(society.pk), f"New complaint: {complaint.title}")
        return self._answer(self.data_create, complaint, scope, actor, status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, complaint_id: int):
        with transaction.atomic():
            complaint = self._owned(scope, actor, complaint_id)
            manages = complaint.society_id in managed_societies(scope)
            if complaint.status not in (OPEN if manages else (Status.PENDING,)):
                raise Conflict(Constants.complaint_wrong_state)
            if "category_id" in changes and changes["category_id"] != complaint.category_id:
                self._check_category(complaint.society_id, changes["category_id"])
            changed = any(getattr(complaint, name) != value for name, value in changes.items())
            for name, value in changes.items():
                setattr(complaint, name, value)
            complaint.save()
            record(complaint, "changed", actor)
            worker = assignee_user(complaint)
            if changed and worker and complaint.status in WITH_WORKER:
                self._tell_one("complaint_changed", complaint, worker, actor, f"Changed: {complaint.title}")
        return self._answer(self.data_update, complaint, scope, actor)

    def cancel_extract(self, scope: TenantScope, actor, complaint_id: int):
        """Before work starts."""
        with transaction.atomic():
            complaint = self._owned(scope, actor, complaint_id)
            if complaint.status not in (Status.PENDING, Status.ASSIGNED):
                raise Conflict(Constants.complaint_wrong_state)
            complaint.status = Status.CANCELLED
            complaint.save()
            record(complaint, "cancelled", actor)
            worker = assignee_user(complaint)
            users = [worker] if worker else admins_of(complaint.society_id)
            announce("complaint_cancelled", complaint, users, f"Cancelled: {complaint.title}")
            complaint_closed(complaint, actor)
        return self._answer(self.data_cancel, complaint, scope, actor)

    # The admin's side.

    def assign_extract(self, params, scope: TenantScope, actor, complaint_id: int):
        found = self._managed(scope, complaint_id)
        with transaction.atomic():
            # The society lock keeps the person from leaving while they are being given work.
            lock_society(scope, found.society_id)
            complaint = self._managed(scope, complaint_id, lock=True)
            if complaint.status not in (Status.PENDING, Status.ASSIGNED, Status.IN_PROGRESS):
                raise Conflict(Constants.complaint_wrong_state)
            previous = assignee_user(complaint)
            self._give(complaint, params)
            if previous and previous != assignee_user(complaint):
                self._tell_one(
                    "complaint_unassigned", complaint, previous, actor, f"Given to someone else: {complaint.title}"
                )
            complaint.status = Status.ASSIGNED
            complaint.save()
            record(complaint, "assigned", actor, params.note)
            users = [u for u in (assignee_user(complaint), complaint.raised_by_id) if u and u != actor.pk]
            announce("complaint_assigned", complaint, users, f"Assigned: {complaint.title}")
        return self._answer(self.data_assign, complaint, scope, actor)

    def reject_extract(self, params, scope: TenantScope, actor, complaint_id: int):
        allowed = (Status.PENDING, Status.ASSIGNED, Status.IN_PROGRESS)
        return self._admin_move(
            scope, actor, complaint_id, allowed, Status.REJECTED, "rejected", params.note, self.data_reject
        )

    def confirm_extract(self, params, scope: TenantScope, actor, complaint_id: int):
        return self._admin_move(
            scope, actor, complaint_id, (Status.IN_REVIEW,), Status.COMPLETED, "completed", params.note,
            self.data_confirm,
        )

    def send_back_extract(self, params, scope: TenantScope, actor, complaint_id: int):
        return self._admin_move(
            scope, actor, complaint_id, (Status.IN_REVIEW,), Status.IN_PROGRESS, "sent_back", params.note,
            self.data_send_back,
        )

    def _admin_move(self, scope, actor, complaint_id, allowed, to, action, note, message):
        with transaction.atomic():
            complaint = self._managed(scope, complaint_id, lock=True)
            if complaint.status not in allowed:
                raise Conflict(Constants.complaint_wrong_state)
            # Nobody left to send it back to.
            if action == "sent_back" and assignee_user(complaint) is None and not complaint.assigned_user_id:
                to = Status.PENDING
            complaint.status = to
            if to == Status.COMPLETED:
                complaint.completed_at = timezone.now()
            complaint.save()
            record(complaint, action, actor, note)
            # Only the worker needs to know it came back.
            person = assignee_user(complaint) if action == "sent_back" else complaint.raised_by_id
            users = [person] if person and person != actor.pk else []
            announce(f"complaint_{action}", complaint, users, f"{action.replace('_', ' ').title()}: {complaint.title}")
            if to == Status.REJECTED:
                complaint_closed(complaint, actor)
        return self._answer(message, complaint, scope, actor)

    def hide_extract(self, params, scope: TenantScope, actor, complaint_id: int):
        return self._set_hidden(scope, actor, complaint_id, True, params.note, self.data_hide)

    def unhide_extract(self, params, scope: TenantScope, actor, complaint_id: int):
        return self._set_hidden(scope, actor, complaint_id, False, params.note, self.data_unhide)

    def _set_hidden(self, scope, actor, complaint_id, hidden, note, message):
        with transaction.atomic():
            complaint = self._managed(scope, complaint_id, lock=True)
            if complaint.is_hidden != hidden:
                complaint.is_hidden = hidden
                complaint.save()
                record(complaint, "hidden" if hidden else "unhidden", actor, note)
        return self._answer(message, complaint, scope, actor)

    # Whoever does the work, or an admin recording it for them.

    def start_extract(self, params, scope: TenantScope, actor, complaint_id: int):
        with transaction.atomic():
            complaint = self._worked(scope, actor, complaint_id)
            if complaint.status != Status.ASSIGNED:
                raise Conflict(Constants.complaint_wrong_state)
            complaint.status = Status.IN_PROGRESS
            complaint.save()
            record(complaint, "started", actor, params.note)
            announce("complaint_started", complaint, [complaint.raised_by_id], f"Started: {complaint.title}")
        return self._answer(self.data_start, complaint, scope, actor)

    def complete_extract(self, params, scope: TenantScope, actor, complaint_id: int):
        """An admin's own word completes it; anyone else's goes to an admin for review."""
        with transaction.atomic():
            complaint = self._worked(scope, actor, complaint_id)
            if complaint.status != Status.IN_PROGRESS:
                raise Conflict(Constants.complaint_wrong_state)
            if complaint.society_id in managed_societies(scope):
                complaint.status, complaint.completed_at = Status.COMPLETED, timezone.now()
                action, users = "completed", [complaint.raised_by_id]
            else:
                complaint.status = Status.IN_REVIEW
                action, users = "in_review", admins_of(complaint.society_id)
            complaint.save()
            record(complaint, action, actor, params.note)
            announce(f"complaint_{action}", complaint, users, f"Finished: {complaint.title}")
        return self._answer(self.data_complete, complaint, scope, actor)

    # Whoever raised it.

    def reopen_extract(self, params, scope: TenantScope, actor, complaint_id: int):
        with transaction.atomic():
            complaint = self._raised(scope, actor, complaint_id)
            if complaint.status != Status.COMPLETED:
                raise Conflict(Constants.complaint_wrong_state)
            complaint.status, complaint.completed_at = Status.PENDING, None
            complaint.assigned_user = complaint.assigned_staff = complaint.assigned_provider = None
            # The next completion is rated afresh; this rating stays in the history.
            complaint.rating, complaint.feedback = None, ""
            complaint.save()
            record(complaint, "reopened", actor, params.note)
            announce("complaint_reopened", complaint, admins_of(complaint.society_id), f"Reopened: {complaint.title}")
        return self._answer(self.data_reopen, complaint, scope, actor)

    def feedback_extract(self, params, scope: TenantScope, actor, complaint_id: int):
        with transaction.atomic():
            complaint = self._raised(scope, actor, complaint_id)
            if complaint.status != Status.COMPLETED:
                raise Conflict(Constants.complaint_wrong_state)
            if complaint.rating:
                raise Conflict(Constants.complaint_rated)
            complaint.rating, complaint.feedback = params.rating, params.comment
            complaint.save()
            record(complaint, "rated", actor, f"{params.rating}/5 {params.comment}".strip())
        return self._answer(self.data_feedback, complaint, scope, actor)

    # Helpers.

    @staticmethod
    def _answer(message, complaint, scope, user, code: int = status.HTTP_200_OK):
        return success_response(message, rows([complaint.pk], scope, user)[0], code)

    @staticmethod
    def _tell_one(event: str, complaint: Complaint, user_id: int, actor, body: str) -> None:
        if user_id != actor.pk:
            data = {"complaintId": complaint.pk, "societyId": complaint.society_id}
            publish(event, data, [], users=[user_id], title="Complaint", body=body)

    @staticmethod
    def _check_category(society_id: int, category_id: int) -> None:
        category = ComplaintCategory.objects.filter(pk=category_id, society_id=society_id).first()
        if category is None:
            raise Http404
        if not category.is_active:
            raise Conflict(Constants.category_inactive)

    @staticmethod
    def _give(complaint: Complaint, params) -> None:
        complaint.assigned_user = complaint.assigned_staff = complaint.assigned_provider = None
        if params.admin_id:
            if params.admin_id not in admins_of(complaint.society_id):
                raise Http404
            complaint.assigned_user_id = params.admin_id
        elif params.staff_id:
            complaint.assigned_staff = Staff.objects.filter(
                pk=params.staff_id, society_id=complaint.society_id, left_on__isnull=True
            ).first()
            if complaint.assigned_staff is None:
                raise Http404
        else:
            complaint.assigned_provider = ServiceProvider.objects.filter(
                pk=params.provider_id, society_id=complaint.society_id, is_active=True
            ).first()
            if complaint.assigned_provider is None:
                raise Http404

    @staticmethod
    def _seen(scope: TenantScope, user, complaint_id: int) -> Complaint:
        complaint = visible_complaints(scope, user).filter(pk=complaint_id).first()
        if complaint is None:
            raise Http404
        return complaint

    @staticmethod
    def _lock(queryset) -> Complaint:
        complaint = (
            queryset.select_for_update(of=("self",), no_key=True)
            .select_related("society__organization")
            .first()
        )
        if complaint is None:
            raise Http404
        return complaint

    def _managed(self, scope: TenantScope, complaint_id: int, lock: bool = False) -> Complaint:
        queryset = Complaint.objects.filter(pk=complaint_id, society_id__in=managed_societies(scope))
        if lock:
            return self._lock(queryset)
        complaint = queryset.first()
        if complaint is None:
            raise Http404
        return complaint

    def _worked(self, scope: TenantScope, user, complaint_id: int) -> Complaint:
        allowed = Complaint.objects.filter(society_id__in=managed_societies(scope)) | (
            Complaint.objects.filter(assigned_to(scope, user))
        )
        return self._lock(Complaint.objects.filter(pk=complaint_id, pk__in=allowed.values("pk")))

    def _raised(self, scope: TenantScope, user, complaint_id: int) -> Complaint:
        """By the caller, who can still see it: moving out ends this too."""
        visible = visible_complaints(scope, user).filter(raised_by=user)
        return self._lock(Complaint.objects.filter(pk=complaint_id, pk__in=visible.values("pk")))

    def _owned(self, scope: TenantScope, user, complaint_id: int) -> Complaint:
        """The raiser or an admin."""
        allowed = visible_complaints(scope, user).filter(raised_by=user) | Complaint.objects.filter(
            society_id__in=managed_societies(scope)
        )
        return self._lock(Complaint.objects.filter(pk=complaint_id, pk__in=allowed.values("pk")))
