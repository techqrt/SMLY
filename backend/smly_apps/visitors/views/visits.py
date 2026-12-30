"""A visit: registered at the gate, answered by the flat, then entry and exit."""
import datetime as dt

from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.access.permission_registry import Perm
from smly_apps.audit.models import AuditLog
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope, build_scope
from smly_apps.gate_operations.models import VehicleEntry
from smly_apps.organizations.dates import zone_of
from smly_apps.organizations.models import Society
from smly_apps.security.models import Gate
from smly_apps.units.models import Flat
from smly_apps.units.views.common import lock_society
from smly_apps.visitors.access import (
    approver_occupancies,
    resident_visits,
    staff_societies,
    viewer_occupancies,
    visible_visits,
)
from smly_apps.visitors.expiry import OPEN, require_current, since, waiting
from smly_apps.visitors.dataclasses.request import CreateVisitRequest, StatisticsRequest
from smly_apps.visitors.models import Visit
from smly_apps.visitors.views.common import (
    announce,
    audit,
    earlier_entry,
    request_digest,
    residents,
    visit_rows,
)
from smly_apps.visitors.views.invitations import redeem, release_code, require_pass

Status = Visit.Status
REJECTIONS_PER_HOUR = 3
CLOSED = (Status.REJECTED, Status.CHECKED_OUT, Status.CANCELLED)
FIXED_ONCE_ANSWERED = ("name", "phone", "purpose", "people")


def managing(user) -> frozenset:
    """Asked apart from the request's scope, which the permission check has already narrowed."""
    return build_scope(user).restrict_to_permissions((Perm.visitor_manage,)).society_ids


def _gate(society_id: int, gate_id: int | None) -> Gate | None:
    if not gate_id:
        return None
    gate = Gate.objects.filter(pk=gate_id, society_id=society_id).first()
    if gate is None:
        raise Http404
    if not gate.is_active:
        raise Conflict(Constants.gate_inactive)
    return gate


def lock_visit(queryset, visit_id: int) -> Visit:
    visit = queryset.select_for_update(of=("self",), no_key=True).select_related("flat").filter(pk=visit_id).first()
    if visit is None:
        raise Http404
    return visit


class VisitView:
    data_get = "Data fetched successfully"
    data_create = "Visitor registered"
    data_repeat = "Visitor already registered"
    data_update = "Visit updated successfully"
    data_approve = "Entry approved"
    data_reject = "Entry rejected"
    data_in = "Entry recorded"
    data_out = "Exit recorded"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user, queryset=None) -> Response:
        if queryset is None:
            queryset = visible_visits(scope, user)
        queryset = apply_list_params(
            queryset.order_by("-created_at", "-pk"), params, search_fields=("name", "phone", "flat__number")
        )
        ids, meta = paginate(queryset.values_list("pk", flat=True), params)
        data = visit_rows(ids, staff_societies(scope), managing(user), params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def active_extract(self, params: GetAll, scope: TenantScope, user) -> Response:
        inside = visible_visits(scope, user).filter(status=Status.CHECKED_IN)
        return self.get_all_extract(params, scope, user, inside)

    def mine_extract(self, params: GetAll, scope: TenantScope, user) -> Response:
        own = Visit.objects.filter(resident_visits(viewer_occupancies(user, scope.society_ids)))
        return self.get_all_extract(params, scope, user, own)

    def pending_extract(self, params: GetAll, scope: TenantScope, user) -> Response:
        own = Visit.objects.filter(resident_visits(approver_occupancies(user, scope.society_ids)), waiting())
        return self.get_all_extract(params, scope, user, own)

    def get_extract(self, scope: TenantScope, user, visit_id: int) -> Response:
        self._seen(scope, user, visit_id)
        return success_response(self.data_get, self._data(scope, user, visit_id))

    def history_extract(self, scope: TenantScope, user, visit_id: int) -> Response:
        visit = self._seen(scope, user, visit_id)
        entries = AuditLog.objects.filter(
            entity_type=Visit._meta.label_lower, entity_id=str(visit.pk)
        ).order_by("created_at", "pk")
        staff = visit.society_id in staff_societies(scope)
        events = [
            {"action": action, "at": at, **({"by": name} if staff else {})}
            for action, at, name in entries.values_list("action", "created_at", "actor__name")
        ]
        return success_response(self.data_get, {"events": events})

    def create_extract(self, params: CreateVisitRequest, key: str, scope: TenantScope, actor) -> Response:
        flat = Flat.objects.filter(pk=params.flat_id, society_id__in=scope.society_ids, is_active=True).first()
        if flat is None:
            raise Http404
        digest = request_digest(key, params)
        with transaction.atomic():
            society = lock_society(scope, flat.society_id)
            earlier = earlier_entry(Visit, society, actor, key, digest)
            if earlier:
                return success_response(self.data_repeat, self._data(scope, actor, earlier.pk))
            gate = _gate(society.pk, params.gate_id)
            users = residents(Visit(flat=flat))
            if not users:
                raise Conflict(Constants.flat_unreachable)
            visit = Visit(
                society=society, flat=flat, gate=gate, name=params.name, phone=params.phone,
                purpose=params.purpose, people=params.people, registered_by=actor,
                idempotency_key=key, request_hash=digest if key else "",
            )
            if params.code:
                invitation = redeem(society, flat.pk, params.code)
                visit.invitation = invitation
                visit.name = params.name or invitation.name
                visit.phone = params.phone or invitation.phone
                visit.status = Status.APPROVED
                visit.decided_by, visit.decided_at = invitation.created_by, timezone.now()
            self._check_repeat(visit, params)
            visit.save()
            audit("visit_registered", visit, actor, {"flat_id": flat.pk, "by_invitation": bool(params.code)})
            body = f"{visit.name} is at the gate" if visit.status == Status.PENDING else f"{visit.name} used a pass"
            announce("visit_registered", visit, users=users, body=f"{body} for flat {flat.number}")
        return success_response(self.data_create, self._data(scope, actor, visit.pk), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, visit_id: int) -> Response:
        with transaction.atomic():
            visit = lock_visit(Visit.objects.for_scope(scope), visit_id)
            if visit.status in CLOSED:
                raise Conflict(Constants.visit_wrong_state)
            cancel = changes.pop("cancelled", False)
            changed = {name: value for name, value in changes.items() if getattr(visit, name) != value}
            if visit.status != Status.PENDING and set(changed) & set(FIXED_ONCE_ANSWERED):
                # The flat approved this person, not whoever the record might be changed to.
                raise Conflict(Constants.visit_details_fixed)
            if "gate_id" in changed:
                _gate(visit.society_id, changed["gate_id"])
            old = {name: getattr(visit, name) for name in changed}
            for name, value in changed.items():
                setattr(visit, name, value)
            if cancel:
                if visit.status not in (Status.PENDING, Status.APPROVED):
                    raise Conflict(Constants.visit_wrong_state)
                old["status"], visit.status = visit.status, Status.CANCELLED
                changed["status"] = visit.status
                release_code(visit)
            if changed:
                visit.save()
                audit("visit_cancelled" if cancel else "visit_updated", visit, actor, changed, old)
                announce("visit_cancelled" if cancel else "visit_updated", visit)
        return success_response(self.data_update, self._data(scope, actor, visit_id))

    def decide_extract(self, scope: TenantScope, actor, visit_id: int, approve: bool) -> Response:
        """Only a resident of the flat: there is no override."""
        own = resident_visits(approver_occupancies(actor, scope.society_ids))
        with transaction.atomic():
            visit = lock_visit(Visit.objects.filter(own), visit_id)
            if visit.status != Status.PENDING:
                raise Conflict(Constants.visit_wrong_state)
            require_current(visit)
            visit.status = Status.APPROVED if approve else Status.REJECTED
            visit.decided_by, visit.decided_at = actor, timezone.now()
            visit.save()
            # The visitor's vehicle carries the same answer.
            VehicleEntry.objects.filter(visit=visit, status=VehicleEntry.Status.PENDING).update(
                status=VehicleEntry.Status(visit.status), decided_by=actor, decided_at=visit.decided_at,
                updated_at=visit.decided_at,
            )
            event = "visit_approved" if approve else "visit_rejected"
            audit(event, visit, actor, {"status": visit.status})
            answer = "may enter" if approve else "may not enter"
            announce(event, visit, users=[visit.registered_by_id], body=f"{visit.name} {answer}")
        return success_response(
            self.data_approve if approve else self.data_reject, self._data(scope, actor, visit_id)
        )

    def move_extract(self, scope: TenantScope, actor, visit_id: int, entering: bool) -> Response:
        with transaction.atomic():
            visit = lock_visit(Visit.objects.for_scope(scope), visit_id)
            if visit.status != (Status.APPROVED if entering else Status.CHECKED_IN):
                raise Conflict(Constants.visit_wrong_state)
            if entering:
                require_current(visit)
                require_pass(visit)
            now = timezone.now()
            if entering:
                visit.status, visit.checked_in_at = Status.CHECKED_IN, now
            else:
                visit.status, visit.checked_out_at = Status.CHECKED_OUT, now
            visit.save()
            event = "visit_checked_in" if entering else "visit_checked_out"
            audit(event, visit, actor, {"status": visit.status})
            users = residents(visit) if entering else []
            announce(event, visit, users=users, body=f"{visit.name} has entered")
        return success_response(
            self.data_in if entering else self.data_out, self._data(scope, actor, visit_id)
        )

    def statistics_extract(self, params: StatisticsRequest, scope: TenantScope) -> Response:
        ids = scope.society_ids
        if params.society_id:
            if params.society_id not in ids:
                raise Http404
            ids = {params.society_id}
        result = []
        for society in Society.objects.select_related("organization").filter(pk__in=ids).order_by("pk"):
            visits = Visit.objects.filter(society=society).annotate(
                day=TruncDate("created_at", tzinfo=zone_of(society))
            )
            if params.from_date:
                visits = visits.filter(day__gte=params.from_date)
            if params.to_date:
                visits = visits.filter(day__lte=params.to_date)
            by_status = dict(visits.values_list("status").annotate(count=Count("pk")))
            result.append(
                {
                    "societyId": society.pk,
                    "total": sum(by_status.values()),
                    "byStatus": by_status,
                    "byDay": [
                        {"date": str(day), "count": count}
                        for day, count in visits.values_list("day").annotate(count=Count("pk")).order_by("day")
                    ],
                }
            )
        return success_response(self.data_get, {"societies": result})

    @staticmethod
    def _check_repeat(visit: Visit, params: CreateVisitRequest) -> None:
        """Call with the society lock."""
        same = Q(phone=visit.phone) if visit.phone else Q(name__iexact=visit.name)
        hour_ago = timezone.now() - dt.timedelta(hours=1)
        refused = Visit.objects.filter(same, flat=visit.flat, status=Status.REJECTED, decided_at__gte=hour_ago)
        if not params.code and refused.count() >= REJECTIONS_PER_HOUR:
            raise Conflict(Constants.visit_rejected_often)
        if params.confirm or not visit.phone:
            return
        present = Q(status=Status.CHECKED_IN) | Q(status__in=OPEN, created_at__gte=since())
        if Visit.objects.filter(present, society=visit.society, phone=visit.phone).exists():
            raise Conflict(Constants.visit_duplicate)

    @staticmethod
    def _seen(scope: TenantScope, user, visit_id: int) -> Visit:
        visit = visible_visits(scope, user).filter(pk=visit_id).first()
        if visit is None:
            raise Http404
        return visit

    @staticmethod
    def _data(scope: TenantScope, user, visit_id: int) -> dict:
        return visit_rows([visit_id], staff_societies(build_scope(user)), managing(user))[0]
