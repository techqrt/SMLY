"""Reading the audit log. Nothing here writes to it.

A society admin reads their society's entries and the sign-ins of its current members. RWP reads
everything of its organization. Sign-in entries carry no organization, so people are found through
their memberships.
"""
import datetime as dt
from zoneinfo import ZoneInfo

from django.db.models import CharField, Q, QuerySet
from django.db.models.functions import Cast
from django.http import Http404
from rest_framework.response import Response

from smly.constants import Roles
from smly_apps.access.models import Membership
from smly_apps.access.permission_registry import Perm
from smly_apps.accounts.models.user import User
from smly_apps.audit.models import AuditLog
from smly_apps.audit.writer import redact
from smly_apps.common.names import known_as
from smly_apps.common.pagination import paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.dates import zone_of
from smly_apps.organizations.models import Organization, Society
from smly_apps.organizations.settings_registry import effective_settings
from smly_apps.organizations.views.society import visible_societies
from smly_apps.system.dataclasses.request import ActivityQuery, AuditQuery, LogQuery

SIGN_IN_ACTIONS = (
    "login", "login_failed", "logout", "password_changed", "password_reset", "profile_updated",
    "refresh_token_reused", "session_revoked", "user_registered",
)
AUDIT_COLUMNS = {
    "pk": "logId", "action": "action", "entity_type": "recordType", "entity_id": "recordId",
    "society_id": "societyId", "actor_id": "actorId", "actor__name": "actorName", "created_at": "createdAt",
}
DETAIL_COLUMNS = {
    **AUDIT_COLUMNS, "old_values": "oldValues", "new_values": "newValues", "ip_address": "ipAddress",
    "user_agent": "userAgent", "request_id": "requestId",
}
SECRET_VALUES = ("old_values", "new_values")


def _whole_organizations(scope: TenantScope) -> frozenset:
    """Where the caller is RWP."""
    return scope.restrict_to_roles((Roles.rwp_super_admin,)).organization_ids


def _narrow_to_society(scope: TenantScope, params: LogQuery) -> int | None:
    """The society asked for, by parameter or header. One the caller cannot read is not found."""
    society_id = params.society_id or scope.selected_society_id
    # RWP also reaches its deactivated societies, which are the ones likely to be looked into.
    if society_id and not visible_societies(scope).filter(pk=society_id).exists():
        raise Http404
    return society_id


def _visible(scope: TenantScope) -> QuerySet:
    societies = scope.restrict_to_permissions((Perm.audit_view,)).society_ids
    query = Q(society_id__in=societies)
    if scope.selected_society_id is None:
        query |= Q(organization_id__in=_whole_organizations(scope))
    return AuditLog.objects.filter(query)


def _zone(scope: TenantScope, society_id: int | None) -> ZoneInfo:
    """The society's own when one society is being read, otherwise the organization's."""
    if society_id is None and not _whole_organizations(scope) and len(scope.society_ids) == 1:
        society_id = next(iter(scope.society_ids))
    if society_id:
        return zone_of(Society.objects.select_related("organization").get(pk=society_id))
    organization = Organization.objects.filter(pk__in=scope.organization_ids).order_by("pk").first()
    return ZoneInfo(effective_settings(organization.settings)["timezone"])


def _between(queryset: QuerySet, scope: TenantScope, params: LogQuery, society_id: int | None) -> QuerySet:
    if not (params.from_date or params.to_date):
        return queryset
    zone = _zone(scope, society_id)
    if params.from_date:
        first = dt.datetime.combine(params.from_date, dt.time.min, zone)
        queryset = queryset.filter(created_at__gte=first)
    if params.to_date:
        after = dt.datetime.combine(params.to_date + dt.timedelta(days=1), dt.time.min, zone)
        queryset = queryset.filter(created_at__lt=after)
    return queryset


def _entry(row: dict, columns: dict) -> dict:
    return {
        public: redact(row[name]) if name in SECRET_VALUES else row[name] for name, public in columns.items()
    }


def _name_actors(rows: list, scope: TenantScope) -> None:
    """RWP sees the account's name. A society sees the name it typed itself (ADR 035)."""
    if _whole_organizations(scope):
        return
    by_society: dict = {}
    for row in rows:
        if row["actor_id"]:
            by_society.setdefault(row["society_id"], []).append(row)
    for society_id, found in by_society.items():
        people = known_as(society_id, [row["actor_id"] for row in found])
        for row in found:
            row["actor__name"] = people[row["actor_id"]][0]


def _person_names(users: list, scope: TenantScope, societies) -> dict:
    """{user id: name} for sign-ins, which belong to no society of their own."""
    if _whole_organizations(scope):
        return dict(User.objects.filter(pk__in=users).values_list("pk", "name"))
    home = dict(
        Membership.objects.filter(user_id__in=users, society_id__in=societies, is_active=True)
        .order_by("-society_id").values_list("user_id", "society_id")
    )
    by_society: dict = {}
    for user, society_id in home.items():
        by_society.setdefault(society_id, []).append(user)
    return {
        user: name
        for society_id, found in by_society.items()
        for user, (name, _) in known_as(society_id, found).items()
    }


class LogsView:
    data_get = "Data fetched successfully"

    def audit_extract(self, params: AuditQuery, scope: TenantScope) -> Response:
        queryset = _visible(scope)
        society_id = _narrow_to_society(scope, params)
        wanted = {
            "society_id": society_id, "action": params.action, "actor_id": params.actor_id,
            "entity_type": params.record_type, "entity_id": params.record_id,
        }
        queryset = queryset.filter(**{name: value for name, value in wanted.items() if value})
        return self._page(_between(queryset, scope, params, society_id), scope, params, AUDIT_COLUMNS)

    def audit_entry_extract(self, scope: TenantScope, log_id: int) -> Response:
        row = _visible(scope).filter(pk=log_id).values(*DETAIL_COLUMNS).first()
        if row is None:
            raise Http404
        _name_actors([row], scope)
        return success_response(self.data_get, _entry(row, DETAIL_COLUMNS))

    def activity_extract(self, params: ActivityQuery, scope: TenantScope) -> Response:
        society_id = _narrow_to_society(scope, params)
        organizations = _whole_organizations(scope) if society_id is None else frozenset()
        societies = scope.restrict_to_permissions((Perm.audit_view,)).society_ids
        if society_id:
            societies = frozenset({society_id})
        queryset = AuditLog.objects.filter(action__in=SIGN_IN_ACTIONS)
        queryset = queryset.filter(self._of(self._people(societies, organizations, params.person_id)))
        if params.action:
            queryset = queryset.filter(action=params.action)
        queryset = _between(queryset, scope, params, society_id).order_by("-created_at", "-pk")
        rows, meta = paginate(
            queryset.values(
                "pk", "action", "actor_id", "entity_id", "new_values", "ip_address", "user_agent", "created_at"
            ),
            params,
        )
        users = [row["actor_id"] or int(row["entity_id"]) for row in rows]
        names = _person_names(users, scope, societies)
        data = [
            {
                "logId": row["pk"], "action": row["action"], "userId": user, "userName": names.get(user, ""),
                "method": (row["new_values"] or {}).get("method"), "ipAddress": row["ip_address"],
                "userAgent": row["user_agent"], "createdAt": row["created_at"],
            }
            for row, user in zip(rows, users, strict=True)
        ]
        return success_response(self.data_get, {"data": data, **meta})

    @staticmethod
    def _people(societies, organizations, person_id: int | None) -> QuerySet:
        """Current members of the societies. RWP also gets past members and people in none."""
        rwp = Membership.objects.filter(role__code=Roles.rwp_super_admin, is_active=True).values("user_id")
        members = Membership.objects.filter(society_id__in=societies, is_active=True).values("user_id")
        # An RWP admin's sign-ins are not for a society to read, even where they also live there.
        query = Q(pk__in=members) & ~Q(pk__in=rwp)
        if organizations:
            ours = Membership.objects.filter(organization_id__in=organizations).values("user_id")
            query = Q(pk__in=ours) | ~Q(pk__in=Membership.objects.values("user_id"))
        found = User.objects.filter(query)
        return found.filter(pk=person_id) if person_id else found

    @staticmethod
    def _of(people: QuerySet) -> Q:
        # A failed sign-in has no actor: the account is the record itself.
        as_text = people.annotate(text=Cast("pk", CharField())).values("text")
        return Q(actor_id__in=people.values("pk")) | Q(
            actor__isnull=True, entity_type=User._meta.label_lower, entity_id__in=as_text
        )

    def _page(self, queryset: QuerySet, scope: TenantScope, params: AuditQuery, columns: dict) -> Response:
        rows, meta = paginate(queryset.order_by("-created_at", "-pk").values(*columns), params)
        _name_actors(rows, scope)
        return success_response(self.data_get, {"data": [_entry(row, columns) for row in rows], **meta})
