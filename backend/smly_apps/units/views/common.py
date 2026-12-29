from django.http import Http404

from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.models import Society


def lock_society(scope: TenantScope, society_id: int) -> Society:
    """Every unit write takes this lock, so parent, child and duplicate checks cannot race.

    Call inside a transaction, then read what the checks depend on.
    """
    if society_id not in scope.society_ids:
        raise Http404
    return Society.objects.select_for_update().get(pk=society_id)
