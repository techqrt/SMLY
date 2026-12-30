"""Searching old gate records. Only `visitor.manage`, and every look is recorded."""
from django.core.files.storage import default_storage
from django.db import DatabaseError
from django.http import FileResponse, Http404
from rest_framework.exceptions import APIException
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.access.permission_registry import Perm
from smly_apps.archive.models import ArchivedRecord
from smly_apps.audit.writer import record_audit
from smly_apps.common.files import download
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.models import Society
from smly_apps.visitors.views.common import signed_link

COLUMNS = {
    "id": "recordId",
    "kind": "kind",
    "source_id": "sourceId",
    "society_id": "societyId",
    "flat_number": "flatNumber",
    "building_name": "buildingName",
    "name": "name",
    "phone": "phone",
    "plate": "plate",
    "occurred_at": "occurredAt",
    "details": "details",
    "files": "files",
}


def _managed(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.visitor_manage,)).society_ids


def _audit(action: str, user, society_id: int, values: dict) -> None:
    society = Society.objects.get(pk=society_id)
    record_audit(
        action=action, entity=society, actor=user, new_values=values,
        organization_id=society.organization_id, society_id=society.pk,
    )


class ArchiveUnavailable(APIException):
    status_code = 503
    default_detail = Constants.archive_unavailable


class ArchiveView:
    data_get = "Data fetched successfully"
    data_link = "Link created"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user, society_id: int) -> Response:
        if society_id not in _managed(scope):
            raise Http404
        queryset = apply_list_params(
            ArchivedRecord.objects.filter(society_id=society_id).order_by("-occurred_at", "-pk"), params,
            search_fields=("name", "phone", "plate", "flat_number"), date_field="occurred_at",
        )
        try:
            rows, meta = paginate(queryset.values(*COLUMNS), params)
            rows = list(rows)
        except DatabaseError:
            raise ArchiveUnavailable from None
        for row in rows:
            # Storage paths stay here; a file is asked for by its place in the list.
            row["files"] = [{"index": i, "type": f["type"]} for i, f in enumerate(row["files"])]
        _audit("archive_searched", user, society_id, {
            "search": params.search_key, "filter": [params.filter_key, params.filter_value],
            "from": params.from_date, "to": params.to_date, "page": params.page_num,
        })
        return success_response(self.data_get, {"data": map_rows(rows, COLUMNS, params.values), **meta})

    def link_extract(self, scope: TenantScope, user, record_id: int, index: int) -> Response:
        _find(scope, record_id, index)
        link = signed_link("archive", record_id, user, index=index)
        return success_response(self.data_link, link)


def _find(scope: TenantScope, record_id: int, index: int) -> tuple:
    try:
        record = ArchivedRecord.objects.filter(pk=record_id, society_id__in=_managed(scope)).first()
    except DatabaseError:
        raise ArchiveUnavailable from None
    if record is None or index >= len(record.files):
        raise Http404
    return record, record.files[index]


def archived_file(scope: TenantScope, user, record_id: int, index: int) -> FileResponse:
    record, entry = _find(scope, record_id, index)
    _audit("archive_file_opened", user, record.society_id, {"record_id": record.pk, "file": entry["type"]})
    suffix = entry["path"].rsplit(".", 1)[-1]
    try:
        stored = default_storage.open(entry["path"])
    except FileNotFoundError:
        raise Http404 from None
    return download(stored, f"{entry['type']}-{record.pk}.{suffix}", entry["contentType"])
