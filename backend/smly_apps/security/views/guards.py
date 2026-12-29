"""`security/guards/` is another door to the staff records, with the same rules."""
from smly_apps.common.tenancy import TenantScope
from smly_apps.staff.models import Staff
from smly_apps.staff.views.staff import StaffView


class GuardView(StaffView):
    data_create = "Guard added successfully"
    data_update = "Guard updated successfully"
    data_delete = "Guard removed successfully"

    @staticmethod
    def base(scope: TenantScope):
        return Staff.objects.for_scope(scope).filter(staff_type=Staff.Type.GUARD)
