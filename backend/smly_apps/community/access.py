"""Who reads which post and poll.

Holders of a community permission see all of their society's. A current owner, tenant or family
member sees what is addressed to their flat's wing or to everyone, wherever they live.
"""
from django.db.models import Q, QuerySet

from smly_apps.access.permission_registry import Perm
from smly_apps.common.permissions import IsMember
from smly_apps.common.tenancy import TenantScope
from smly_apps.community.models import Poll, Post
from smly_apps.organizations.dates import today
from smly_apps.residents.access import current_occupancies
from smly_apps.residents.models import Occupancy


def full_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.community_view, Perm.community_manage)).society_ids


def visible_posts(scope: TenantScope, user, kind: str) -> QuerySet:
    return _posts(scope, user, kind, Q(society_id__in=full_societies(scope)))


def addressed_posts(scope: TenantScope, user, kind: str) -> QuerySet:
    """Only what is addressed to the caller's own flats, whatever else they may read."""
    return _posts(scope, user, kind, Q(pk__in=[]))


def _posts(scope: TenantScope, user, kind: str, query: Q) -> QuerySet:
    for row in _homes(scope, user):
        seen = _addressed(row)
        # A cancelled event stays in view, so that people learn it is off.
        if kind != Post.Kind.EVENT:
            seen &= Q(removed_at__isnull=True)
        if kind == Post.Kind.ANNOUNCEMENT:
            seen &= Q(shows_until__isnull=True) | Q(shows_until__gte=today(row.society))
        query |= seen
    return Post.objects.filter(query, kind=kind)


def visible_polls(scope: TenantScope, user) -> QuerySet:
    query = Q(society_id__in=full_societies(scope))
    for row in _homes(scope, user):
        query |= _addressed(row) & Q(withdrawn_at__isnull=True)
    return Poll.objects.filter(query)


def _homes(scope: TenantScope, user) -> QuerySet:
    return current_occupancies(user, scope.society_ids).select_related("flat", "society__organization")


def _addressed(row: Occupancy) -> Q:
    """What goes to the whole society or to the flat's wing."""
    audience = Q(wing_ids=[])
    if row.flat.wing_id:
        audience |= Q(wing_ids__contains=[row.flat.wing_id])
    return Q(society_id=row.society_id) & audience


def audience_of(post: Post | Poll) -> list:
    """The accounts of the current residents it is addressed to."""
    current = Occupancy.objects.filter(
        society_id=post.society_id, end_date__isnull=True, resident__is_active=True
    )
    if post.wing_ids:
        current = current.filter(flat__wing_id__in=post.wing_ids)
    return list(set(current.values_list("resident__user_id", flat=True)))


class CanRead(IsMember):
    """A community permission, or a flat one holds. Guards, staff and providers have neither."""

    def has_permission(self, request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        scope = request.scope
        return bool(full_societies(scope)) or current_occupancies(request.user, scope.society_ids).exists()
