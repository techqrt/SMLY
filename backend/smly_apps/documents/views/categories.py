from django.db import transaction
from django.http import Http404
from rest_framework import status

from smly_apps.audit.writer import record_audit
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.documents.access import full_societies, resident_documents
from smly_apps.documents.models import Document, DocumentCategory
from smly_apps.organizations.views.common import apply_changes
from smly_apps.units.views.common import lock_society

COLUMNS = {"id": "categoryId", "society_id": "societyId", "name": "name", "is_active": "isActive"}


class CategoryView:
    data_get = "Data fetched successfully"
    data_create = "Category created successfully"
    data_update = "Category updated successfully"
    data_delete = "Category deactivated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user):
        mine = DocumentCategory.objects.for_scope(scope)
        # A resident learns of a category only through a document they can see in it.
        theirs = Document.objects.filter(resident_documents(scope, user)).values("category_id")
        visible = mine.filter(is_active=True, pk__in=theirs) | mine.filter(society_id__in=full_societies(scope))
        queryset = apply_list_params(visible.order_by("name", "pk"), params, search_fields=("name",))
        found, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(found, COLUMNS, params.values), **meta})

    def create_extract(self, params, scope: TenantScope, actor):
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            row = DocumentCategory.objects.create(society=society, name=params.name)
            record_audit(
                action="document_category_created", entity=row, actor=actor, new_values={"name": row.name},
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return success_response(self.data_create, self._data(row), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, category_id: int, message: str = ""):
        with transaction.atomic():
            row = DocumentCategory.objects.for_scope(scope).filter(pk=category_id).first()
            if row is None:
                raise Http404
            apply_changes(
                row, changes, actor, "document_category_updated",
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return success_response(message or self.data_update, self._data(row))

    @staticmethod
    def _data(row: DocumentCategory) -> dict:
        return map_rows(list(DocumentCategory.objects.filter(pk=row.pk).values(*COLUMNS)), COLUMNS)[0]
