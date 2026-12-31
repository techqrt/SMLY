from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.views.society import visible_societies


def reportable(scope: TenantScope) -> frozenset:
    """The societies whose figures may be read: RWP keeps its deactivated ones (ADR 123)."""
    return frozenset(visible_societies(scope).values_list("pk", flat=True))
