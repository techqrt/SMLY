"""Admins see and change everything. Staff read, without costs, and record what was done."""
from django.db.models import QuerySet

from smly_apps.access.permission_registry import Perm
from smly_apps.assets.models import Asset
from smly_apps.common.tenancy import TenantScope


def full_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.asset_view, Perm.asset_manage)).society_ids


def recording_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.asset_record,)).society_ids


def visible_assets(scope: TenantScope) -> QuerySet:
    """Staff see only what is still in use."""
    admin = Asset.objects.filter(society_id__in=full_societies(scope))
    return admin | Asset.objects.filter(society_id__in=recording_societies(scope), is_active=True)
