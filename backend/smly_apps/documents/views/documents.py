import uuid

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status

from smly.constants import Constants
from smly_apps.accounts.models import User
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.files import IMAGES, LINK_SECONDS, PDF, PNG, check_upload, download, make_token, read_token
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope, build_scope
from smly_apps.community.access import audience_of
from smly_apps.community.views.posts import checked_wings
from smly_apps.documents.access import full_societies, resident_documents, visible_documents
from smly_apps.documents.models import Document, DocumentCategory
from smly_apps.notifications.events import publish
from smly_apps.organizations.views.common import apply_changes
from smly_apps.units.views.common import lock_society

SALT = "society-document"
MAX_BYTES = 10 * 1024 * 1024
COLUMNS = {
    "id": "documentId",
    "society_id": "societyId",
    "category_id": "categoryId",
    "category__name": "categoryName",
    "title": "title",
    "description": "description",
    "wing_ids": "wingIds",
    "file_name": "fileName",
    "content_type": "contentType",
    "size": "size",
    "created_at": "createdAt",
}
# Residents never see account names (ADR 035).
STAFF_COLUMNS = {
    **COLUMNS, "admins_only": "adminsOnly", "uploaded_by__name": "uploadedBy", "archived_at": "archivedAt"
}


def _rows(ids: list, scope: TenantScope, values: str = "") -> list:
    full = full_societies(scope)
    found = {r["id"]: r for r in Document.objects.filter(pk__in=ids).values(*STAFF_COLUMNS)}
    result = []
    for pk in ids:
        row = found[pk]
        columns = STAFF_COLUMNS if row["society_id"] in full else COLUMNS
        result.append(map_rows([{name: row[name] for name in columns}], columns, values)[0])
    return result


def _category(society_id: int, category_id: int) -> DocumentCategory:
    row = DocumentCategory.objects.filter(pk=category_id, society_id=society_id).first()
    if row is None:
        raise Http404
    if not row.is_active:
        raise Conflict(Constants.document_category_inactive)
    return row


class DocumentView:
    data_get = "Data fetched successfully"
    data_create = "Document uploaded"
    data_update = "Document updated successfully"
    data_archive = "Document archived"
    data_link = "Link created"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user, mine: bool = False):
        """`mine` is what goes to the caller as a resident, whatever else they may see."""
        documents = (
            Document.objects.filter(resident_documents(scope, user)) if mine else visible_documents(scope, user)
        )
        queryset = apply_list_params(
            documents.order_by("-created_at", "-pk"), params, search_fields=("title", "description")
        )
        found, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": _rows(found, scope, params.values), **meta})

    def get_extract(self, scope: TenantScope, user, document_id: int):
        self._visible(scope, user, document_id)
        return success_response(self.data_get, _rows([document_id], scope)[0])

    def create_extract(self, params, scope: TenantScope, actor):
        """`scope` is narrowed to who may upload."""
        content_type, suffix, name = check_upload(params.file, (PDF, *IMAGES), max_bytes=MAX_BYTES)
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            category = _category(society.pk, params.category_id)
            params.file.name = f"{uuid.uuid4().hex}{suffix}"
            row = Document.objects.create(
                society=society, category=category, title=params.title, description=params.description,
                wing_ids=checked_wings(society.pk, params.wing_ids), admins_only=params.admins_only,
                file=params.file, file_name=name, content_type=content_type, size=params.file.size,
                uploaded_by=actor,
            )
            record_audit(
                action="document_uploaded", entity=row, actor=actor,
                new_values={"title": row.title, "file": name, "adminsOnly": row.admins_only},
                organization_id=row.organization_id, society_id=row.society_id,
            )
            if params.notify and not row.admins_only:
                publish(
                    "document_published", {"documentId": row.pk, "societyId": society.pk}, [],
                    users=audience_of(row), title=row.title, body=row.description, queue=False,
                )
        return success_response(self.data_create, _rows([row.pk], scope)[0], status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, document_id: int):
        with transaction.atomic():
            row = self._locked(scope, document_id)
            if "category_id" in changes and changes["category_id"] != row.category_id:
                _category(row.society_id, changes["category_id"])
            if "wing_ids" in changes:
                changes["wing_ids"] = checked_wings(row.society_id, changes["wing_ids"])
            apply_changes(
                row, changes, actor, "document_updated",
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return success_response(self.data_update, _rows([row.pk], scope)[0])

    def archive_extract(self, scope: TenantScope, actor, document_id: int):
        with transaction.atomic():
            row = self._locked(scope, document_id)
            row.archived_at, row.archived_by = timezone.now(), actor
            row.save(update_fields=["archived_at", "archived_by", "updated_at"])
            record_audit(
                action="document_archived", entity=row, actor=actor, new_values={"title": row.title},
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return success_response(self.data_archive, _rows([row.pk], scope)[0])

    def link_extract(self, scope: TenantScope, user, document_id: int):
        row = self._visible(scope, user, document_id)
        token = make_token(SALT, {"document": row.pk, "user": user.pk})
        data = {"url": f"/api/v1/documents/document-files/{token}/", "expiresIn": LINK_SECONDS}
        return success_response(self.data_link, data)

    def download_extract(self, token: str):
        claim = read_token(SALT, token)
        user = User.objects.filter(pk=claim["user"], is_active=True).first()
        if user is None:
            raise Http404
        # Asked again: access may have ended since the link was made.
        row = self._visible(build_scope(user), user, claim["document"])
        suffix = row.file.name.rsplit(".", 1)[-1]
        content_type = {"pdf": PDF, "png": PNG}.get(suffix, "image/jpeg")
        return download(row.file, row.file_name, content_type)

    @staticmethod
    def _visible(scope: TenantScope, user, document_id: int) -> Document:
        row = visible_documents(scope, user).filter(pk=document_id).first()
        if row is None:
            raise Http404
        return row

    @staticmethod
    def _locked(scope: TenantScope, document_id: int) -> Document:
        row = (
            Document.objects.select_for_update(of=("self",))
            .select_related("society")
            .filter(pk=document_id, society_id__in=scope.society_ids)
            .first()
        )
        if row is None:
            raise Http404
        if row.archived_at:
            raise Conflict(Constants.document_archived)
        return row
