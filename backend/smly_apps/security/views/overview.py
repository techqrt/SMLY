"""Guard activity, the dashboard and the signed file download."""
from django.db.models import Q
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.accounts.models import User
from smly_apps.audit.models import AuditLog
from smly_apps.common.files import download, read_token
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope, build_scope
from smly_apps.security.dataclasses.request import DashboardRequest
from smly_apps.security.models import GuardShift, HandoverReport, Incident, IncidentPhoto
from smly_apps.security.views.common import CHECKOUT_GRACE, SALT, managed, shift_rows, visible_shifts
from smly_apps.security.views.handover import handover_rows
from smly_apps.staff.models import Staff
from smly_apps.visitors.expiry import waiting as waiting_visits
from smly_apps.visitors.models import Visit

ACTIVITY_COLUMNS = {
    "id": "activityId",
    "society_id": "societyId",
    "actor_id": "userId",
    "actor__name": "userName",
    "action": "action",
    "entity_type": "entity",
    "entity_id": "entityId",
    "created_at": "createdAt",
}


class OverviewView:
    data_get = "Data fetched successfully"

    def activity_extract(self, params: GetAll, scope: TenantScope) -> Response:
        """What guards did. The stored old and new values stay out."""
        guards = Staff.objects.for_scope(scope).filter(staff_type=Staff.Type.GUARD, user__isnull=False)
        by_guard = Q(pk__in=[])
        for society_id in scope.society_ids:
            users = guards.filter(society_id=society_id).values("user_id")
            by_guard |= Q(society_id=society_id, actor_id__in=users)
        ours = Q(entity_type__startswith="security.") | Q(entity_type__startswith="visitors.")
        queryset = AuditLog.objects.filter(by_guard, ours)
        queryset = apply_list_params(queryset.order_by("-created_at", "-pk"), params)
        rows, meta = paginate(queryset.values(*ACTIVITY_COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(rows, ACTIVITY_COLUMNS, params.values), **meta})

    def dashboard_extract(self, params: DashboardRequest, scope: TenantScope, user) -> Response:
        allowed = scope.society_ids
        if params.society_id:
            if params.society_id not in allowed:
                raise Http404
            allowed = {params.society_id}
        now = timezone.now()
        managing = managed(scope)
        result = []
        for society_id in sorted(allowed):
            shifts = GuardShift.objects.filter(society_id=society_id, cancelled_at__isnull=True)
            running = shifts.filter(starts_at__lte=now, ends_at__gt=now)
            unfinished = Q(ends_at__gt=now) | Q(checked_in_at__isnull=False, ends_at__gt=now - CHECKOUT_GRACE)
            mine = shifts.filter(unfinished, staff__user=user, staff__left_on__isnull=True, checked_out_at__isnull=True)
            waiting = HandoverReport.objects.filter(society_id=society_id, acknowledged_at__isnull=True)
            written = HandoverReport.objects.filter(society_id=society_id)
            latest = handover_rows(written.order_by("-created_at", "-pk")[:1])
            data = {
                "societyId": society_id,
                "myShift": next(iter(shift_rows(list(mine.order_by("starts_at").values_list("pk", flat=True)[:1]))), None),
                "openIncidents": Incident.objects.filter(
                    society_id=society_id, status=Incident.Status.OPEN
                ).count(),
                "unacknowledgedHandovers": waiting.count(),
                "latestHandover": next(iter(latest), None),
                "pendingVisitors": Visit.objects.filter(waiting_visits(), society_id=society_id).count(),
            }
            if society_id in managing:
                on_duty = shifts.filter(checked_in_at__isnull=False, checked_out_at__isnull=True, ends_at__gt=now)
                data["onDuty"] = shift_rows(list(on_duty.order_by("starts_at").values_list("pk", flat=True)))
                absent = running.filter(checked_in_at__isnull=True)
                data["notCheckedIn"] = shift_rows(list(absent.order_by("starts_at").values_list("pk", flat=True)))
            result.append(data)
        return success_response(self.data_get, {"societies": result})

    def download_extract(self, token: str) -> FileResponse:
        claim = read_token(SALT, token)
        user = User.objects.filter(pk=claim["user"], is_active=True).first()
        if user is None:
            raise Http404
        # Asked again: access may have ended since the link was made.
        scope = build_scope(user).restrict_to_permissions((Perm.security_view,))
        if claim["kind"] == "checkin":
            shift = visible_shifts(scope, user).filter(pk=claim["file"]).first()
            if shift is None or not shift.check_in_photo:
                raise Http404
            suffix = shift.check_in_photo.name.rsplit(".", 1)[-1]
            content_type = "image/png" if suffix == "png" else "image/jpeg"
            return download(shift.check_in_photo, f"check-in-{shift.pk}.{suffix}", content_type)
        photo = IncidentPhoto.objects.for_scope(scope).filter(pk=claim["file"], hidden_at__isnull=True).first()
        if photo is None:
            raise Http404
        return download(photo.file, photo.name, photo.content_type)
