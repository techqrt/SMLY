"""Visitor photos and identity documents: private, and each opening of a document is audited."""
from django.db import transaction
from django.http import FileResponse, Http404
from rest_framework import status
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.access.permission_registry import Perm
from smly_apps.accounts.models import User
from smly_apps.archive.views import archived_file
from smly_apps.common.exceptions import Conflict
from smly_apps.common.files import IMAGES, PDF, check_upload, download, read_token
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope, build_scope
from smly_apps.gate_operations.views.vehicles import VehicleView
from smly_apps.visitors.access import visible_visits
from smly_apps.visitors.models import Visit, VisitDocument
from smly_apps.visitors.views.common import SALT, announce, audit, signed_link, stored_name
from smly_apps.visitors.views.visits import CLOSED, lock_visit

MAX_DOCUMENTS = 3


def _documents(scope: TenantScope):
    managed = scope.restrict_to_permissions((Perm.visitor_manage,))
    return VisitDocument.objects.for_scope(managed)


class VisitFileView:
    data_photo = "Photo saved"
    data_document = "Document saved"
    data_link = "Link created"

    def add_photo_extract(self, upload, scope: TenantScope, actor, visit_id: int) -> Response:
        _, suffix, _ = check_upload(upload, IMAGES)
        with transaction.atomic():
            visit = self._open(scope, visit_id)
            if visit.photo:
                raise Conflict(Constants.photo_exists)
            upload.name = stored_name(suffix)
            visit.photo = upload
            visit.save()
            audit("visit_photo_added", visit, actor, {"size": upload.size})
            announce("visit_updated", visit)
        return success_response(self.data_photo, {"hasPhoto": True}, status.HTTP_201_CREATED)

    def add_document_extract(self, upload, scope: TenantScope, actor, visit_id: int) -> Response:
        kind, suffix, _ = check_upload(upload, (PDF, *IMAGES))
        with transaction.atomic():
            visit = self._open(scope, visit_id)
            if visit.documents.count() >= MAX_DOCUMENTS:
                raise Conflict(Constants.document_limit)
            upload.name = stored_name(suffix)
            row = VisitDocument.objects.create(
                society=visit.society, visit=visit, file=upload, content_type=kind, size=upload.size,
                uploaded_by=actor,
            )
            audit("visit_document_added", visit, actor, {"document_id": row.pk})
        data = {"documentId": row.pk, "contentType": kind, "size": row.size}
        return success_response(self.data_document, data, status.HTTP_201_CREATED)

    def photo_link_extract(self, scope: TenantScope, user, visit_id: int) -> Response:
        visit = visible_visits(scope, user).filter(pk=visit_id).first()
        if visit is None or not visit.photo:
            raise Http404
        return success_response(self.data_link, signed_link("photo", visit.pk, user))

    def document_link_extract(self, scope: TenantScope, user, visit_id: int, document_id: int) -> Response:
        row = _documents(scope).filter(pk=document_id, visit_id=visit_id).first()
        if row is None:
            raise Http404
        return success_response(self.data_link, signed_link("document", row.pk, user))

    def download_extract(self, token: str) -> FileResponse:
        claim = read_token(SALT, token)
        user = User.objects.filter(pk=claim["user"], is_active=True).first()
        if user is None:
            raise Http404
        # Asked again: access may have ended since the link was made.
        scope = build_scope(user)
        if claim["kind"] == "photo":
            visit = visible_visits(scope, user).filter(pk=claim["file"]).first()
            if visit is None or not visit.photo:
                raise Http404
            suffix = visit.photo.name.rsplit(".", 1)[-1]
            content_type = "image/png" if suffix == "png" else "image/jpeg"
            return download(visit.photo, f"visitor-{visit.pk}.{suffix}", content_type)
        if claim["kind"] == "vehicle":
            entry = VehicleView().visible(scope, user).filter(pk=claim["file"]).first()
            if entry is None or not entry.photo:
                raise Http404
            suffix = entry.photo.name.rsplit(".", 1)[-1]
            content_type = "image/png" if suffix == "png" else "image/jpeg"
            return download(entry.photo, f"vehicle-{entry.pk}.{suffix}", content_type)
        if claim["kind"] == "archive":
            return archived_file(scope, user, claim["file"], claim["index"])
        row = _documents(scope).filter(pk=claim["file"]).select_related("visit").first()
        if row is None:
            raise Http404
        audit("visit_document_opened", row.visit, user, {"document_id": row.pk})
        suffix = row.file.name.rsplit(".", 1)[-1]
        return download(row.file, f"document-{row.pk}.{suffix}", row.content_type)

    @staticmethod
    def _open(scope: TenantScope, visit_id: int) -> Visit:
        visit = lock_visit(Visit.objects.for_scope(scope), visit_id)
        if visit.status in CLOSED:
            raise Conflict(Constants.visit_wrong_state)
        return visit
