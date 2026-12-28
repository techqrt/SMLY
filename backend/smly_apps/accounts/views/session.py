from django.db import transaction
from django.http import Http404
from rest_framework.response import Response

from smly_apps.accounts.models import User, UserSession
from smly_apps.audit.writer import record_audit
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response

SESSION_COLUMNS = {
    "id": "sessionId",
    "device_name": "deviceName",
    "user_agent": "userAgent",
    "ip_address": "ipAddress",
    "created_at": "createdAt",
    "last_used_at": "lastUsedAt",
}


class SessionView:
    data_get = "Data fetched successfully"
    data_revoke = "Session revoked successfully"

    def get_all_extract(self, params: GetAll, user: User, session_id: str) -> Response:
        queryset = apply_list_params(
            UserSession.active_for(user).order_by("-last_used_at", "pk"), params, search_fields=("device_name",)
        )
        rows, meta = paginate(queryset.values(*SESSION_COLUMNS), params)
        data = map_rows(rows, SESSION_COLUMNS, params.values)
        for row, source in zip(data, rows):
            row["isCurrent"] = str(source["id"]) == session_id
        return success_response(self.data_get, {"data": data, **meta})

    def revoke_extract(self, user: User, session_id) -> Response:
        with transaction.atomic():
            session = UserSession.active_for(user).filter(pk=session_id).first()
            if session is None:
                raise Http404
            UserSession.revoke(UserSession.objects.filter(pk=session.pk))
            record_audit(action="session_revoked", entity=session, actor=user)
        return success_response(self.data_revoke)
