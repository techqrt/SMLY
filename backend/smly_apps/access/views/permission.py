from rest_framework.response import Response

from smly_apps.access.models import Permission
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response

PERMISSION_COLUMNS = {"code": "code", "name": "name", "module": "module", "level": "level"}


class PermissionView:
    data_get = "Data fetched successfully"

    def get_all_extract(self, params: GetAll) -> Response:
        queryset = apply_list_params(Permission.objects.all(), params, search_fields=("code", "name"))
        rows, meta = paginate(queryset.values(*PERMISSION_COLUMNS), params)
        data = map_rows(rows, PERMISSION_COLUMNS, params.values)
        return success_response(self.data_get, {"data": data, **meta})
