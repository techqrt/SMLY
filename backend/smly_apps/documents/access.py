"""Who sees which document.

Holders of a document permission see all of their society's. A current owner, tenant or family
member sees what goes to their flat's wing or to everyone, unless it is kept for admins.
"""
from django.db.models import Q, QuerySet

from smly_apps.access.permission_registry import Perm
from smly_apps.common.permissions import IsMember
from smly_apps.common.tenancy import TenantScope
from smly_apps.documents.models import Document
from smly_apps.residents.access import current_occupancies


def full_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.document_view, Perm.document_manage)).society_ids


def resident_documents(scope: TenantScope, user) -> Q:
    query = Q(pk__in=[])
    for row in current_occupancies(user, scope.society_ids).select_related("flat"):
        audience = Q(wing_ids=[])
        if row.flat.wing_id:
            audience |= Q(wing_ids__contains=[row.flat.wing_id])
        query |= Q(society_id=row.society_id) & audience
    return query & Q(admins_only=False, archived_at__isnull=True)


def visible_documents(scope: TenantScope, user) -> QuerySet:
    return Document.objects.filter(Q(society_id__in=full_societies(scope)) | resident_documents(scope, user))


class CanRead(IsMember):
    """A document permission, or a flat one holds. Guards, staff and providers have neither."""

    def has_permission(self, request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        scope = request.scope
        return bool(full_societies(scope)) or current_occupancies(request.user, scope.society_ids).exists()
