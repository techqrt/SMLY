import hashlib
import uuid
from dataclasses import replace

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
from smly_apps.common.names import known_as
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope, build_scope
from smly_apps.community.access import audience_of
from smly_apps.community.views.common import messages, retract
from smly_apps.community.views.posts import checked_wings
from smly_apps.documents.access import full_societies, resident_documents, visible_documents
from smly_apps.documents.models import Document, DocumentCategory
from smly_apps.notifications.events import publish
from smly_apps.organizations.views.common import apply_changes
from smly_apps.units.views.common import lock_society
from smly_apps.visitors.views.common import request_digest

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
    **COLUMNS, "admins_only": "adminsOnly", "uploaded_by_id": "uploadedBy", "archived_at": "archivedAt"
}


def _rows(ids: list, scope: TenantScope, values: str = "") -> list:
    full = full_societies(scope)
    found = {r["id"]: r for r in Document.objects.filter(pk__in=ids).values(*STAFF_COLUMNS)}
    people: dict = {}
    for row in found.values():
        people.setdefault(row["society_id"], set()).add(row["uploaded_by_id"])
    names = {society: known_as(society, users) for society, users in people.items()}
    result = []
    for pk in ids:
        row = found[pk]
        row["uploaded_by_id"] = names[row["society_id"]][row["uploaded_by_id"]][0]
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
    data_repeat = "Already uploaded"
    data_restore = "Document restored"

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

    def create_extract(self, params, key: str, scope: TenantScope, actor):
        """`scope` is narrowed to who may upload. A repeated `Idempotency-Key` uploads once."""
        content_type, suffix, name = check_upload(params.file, (PDF, *IMAGES), max_bytes=MAX_BYTES)
        digest = ""
        if key:
            content = hashlib.sha256(b"".join(params.file.chunks())).hexdigest()
            params.file.seek(0)
            digest = request_digest(key, replace(params, file=content))
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            if key:
                earlier = Document.objects.filter(society=society, uploaded_by=actor, idempotency_key=key).first()
                if earlier:
                    if earlier.request_hash != digest:
                        raise Conflict(Constants.request_key_reused)
                    return success_response(self.data_repeat, _rows([earlier.pk], scope)[0])
            category = _category(society.pk, params.category_id)
            replaced = None
            if params.replaces_id:
                replaced = self._locked(scope, params.replaces_id)
                if replaced.society_id != society.pk:
                    raise Http404
            params.file.name = f"{uuid.uuid4().hex}{suffix}"
            row = Document.objects.create(
                society=society, category=category, title=params.title, description=params.description,
                wing_ids=checked_wings(society.pk, params.wing_ids), admins_only=params.admins_only,
                file=params.file, file_name=name, content_type=content_type, size=params.file.size,
                uploaded_by=actor, idempotency_key=key, request_hash=digest,
            )
            record_audit(
                action="document_uploaded", entity=row, actor=actor,
                new_values={"title": row.title, "file": name, "adminsOnly": row.admins_only},
                organization_id=row.organization_id, society_id=row.society_id,
            )
            if replaced:
                self._archive(replaced, actor, {"replacedBy": row.pk})
            if params.notify and not row.admins_only:
                self._tell(row, "published", row.title, audience_of(row))
        return success_response(self.data_create, _rows([row.pk], scope)[0], status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, document_id: int):
        notify = changes.pop("notify", False)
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
            sent = messages(row.society_id, documentId=row.pk)
            if row.admins_only:
                retract(sent)
            else:
                audience = audience_of(row)
                retract(sent.exclude(user_id__in=audience))
                # What has not been sent yet must not carry the old words.
                sent.filter(event="document_published").update(title=row.title, body=row.description[:300])
                if notify:
                    had = set(sent.filter(hidden_at__isnull=True).values_list("user_id", flat=True))
                    self._tell(row, "published", row.title, [user for user in audience if user not in had])
                    self._tell(row, "updated", f"Updated: {row.title}", [user for user in audience if user in had])
        return success_response(self.data_update, _rows([row.pk], scope)[0])

    def archive_extract(self, scope: TenantScope, actor, document_id: int):
        with transaction.atomic():
            row = self._locked(scope, document_id)
            self._archive(row, actor)
        return success_response(self.data_archive, _rows([row.pk], scope)[0])

    def restore_extract(self, scope: TenantScope, actor, document_id: int):
        with transaction.atomic():
            row = self._row(scope, document_id)
            if not row.archived_at:
                raise Conflict(Constants.document_not_archived)
            row.archived_at, row.archived_by = None, None
            row.save(update_fields=["archived_at", "archived_by", "updated_at"])
            record_audit(
                action="document_restored", entity=row, actor=actor, new_values={"title": row.title},
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return success_response(self.data_restore, _rows([row.pk], scope)[0])

    @staticmethod
    def _archive(row: Document, actor, extra: dict | None = None) -> None:
        row.archived_at, row.archived_by = timezone.now(), actor
        row.save(update_fields=["archived_at", "archived_by", "updated_at"])
        record_audit(
            action="document_archived", entity=row, actor=actor,
            new_values={"title": row.title, **(extra or {})},
            organization_id=row.organization_id, society_id=row.society_id,
        )
        retract(messages(row.society_id, documentId=row.pk))

    @staticmethod
    def _tell(row: Document, what: str, title: str, users: list) -> None:
        publish(
            f"document_{what}", {"documentId": row.pk, "societyId": row.society_id}, [],
            users=users, title=title[:150], body=row.description, queue=False,
        )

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
    def _row(scope: TenantScope, document_id: int) -> Document:
        row = (
            Document.objects.select_for_update(of=("self",))
            .select_related("society")
            .filter(pk=document_id, society_id__in=scope.society_ids)
            .first()
        )
        if row is None:
            raise Http404
        return row

    def _locked(self, scope: TenantScope, document_id: int) -> Document:
        """One the caller may still change."""
        row = self._row(scope, document_id)
        if row.archived_at:
            raise Conflict(Constants.document_archived)
        return row
