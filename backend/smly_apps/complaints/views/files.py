"""Photos and documents on a complaint: private, opened through a short-lived link."""
import hashlib
import uuid

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status

from smly.constants import Constants
from smly_apps.accounts.models import User
from smly_apps.common.exceptions import Conflict
from smly_apps.common.files import IMAGES, LINK_SECONDS, PDF, PNG, check_upload, download, make_token, read_token
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope, build_scope
from smly_apps.complaints.access import assigned_to, full_societies, managed_societies, visible_complaints
from smly_apps.complaints.models import Complaint, ComplaintFile
from smly_apps.complaints.views.common import record
from smly_apps.complaints.views.complaints import OPEN, ComplaintView

SALT = "complaint-file"
MAX_FILES = 5


def _visible_file(scope: TenantScope, user, file_id: int) -> ComplaintFile:
    """Admins, whoever does the work and whoever raised it; not the neighbours."""
    allowed = (
        Complaint.objects.filter(society_id__in=full_societies(scope))
        | Complaint.objects.filter(assigned_to(scope, user))
        | visible_complaints(scope, user).filter(raised_by=user)
    )
    row = ComplaintFile.objects.filter(
        pk=file_id, complaint_id__in=allowed.values("pk"), removed_at__isnull=True
    ).first()
    if row is None:
        raise Http404
    return row


class ComplaintFileView:
    data_add = "File attached"
    data_link = "Link created"
    data_repeat = "This file is already attached"
    data_remove = "File removed"

    def add_extract(self, upload, scope: TenantScope, actor, complaint_id: int):
        kind, suffix, _ = check_upload(upload, (PDF, *IMAGES))
        digest = hashlib.sha256(upload.read()).hexdigest()
        upload.seek(0)
        with transaction.atomic():
            complaint = ComplaintView()._owned(scope, actor, complaint_id)
            if complaint.status not in OPEN:
                raise Conflict(Constants.complaint_wrong_state)
            attached = ComplaintFile.objects.filter(complaint=complaint)
            same = attached.filter(digest=digest, removed_at__isnull=True).first()
            if same:
                data = {"fileId": same.pk, "contentType": same.content_type, "size": same.size}
                return success_response(self.data_repeat, data)
            # Removed files are kept, so they are counted too, more loosely.
            if attached.filter(removed_at__isnull=True).count() >= MAX_FILES or attached.count() >= 2 * MAX_FILES:
                raise Conflict(Constants.complaint_file_limit)
            upload.name = f"{uuid.uuid4().hex}{suffix}"
            row = ComplaintFile.objects.create(
                society=complaint.society, complaint=complaint, file=upload, content_type=kind,
                size=upload.size, uploaded_by=actor, digest=digest,
            )
            record(complaint, "file_added", actor)
        data = {"fileId": row.pk, "contentType": kind, "size": row.size}
        return success_response(self.data_add, data, status.HTTP_201_CREATED)

    def link_extract(self, scope: TenantScope, user, complaint_id: int, file_id: int):
        row = _visible_file(scope, user, file_id)
        if row.complaint_id != complaint_id:
            raise Http404
        token = make_token(SALT, {"file": row.pk, "user": user.pk})
        data = {"url": f"/api/v1/complaints/complaint-files/{token}/", "expiresIn": LINK_SECONDS}
        return success_response(self.data_link, data)

    def remove_extract(self, scope: TenantScope, actor, complaint_id: int, file_id: int):
        """Kept, but shown to nobody. Its uploader while the complaint is open, or an admin at any time."""
        with transaction.atomic():
            row = _visible_file(scope, actor, file_id)
            if row.complaint_id != complaint_id:
                raise Http404
            complaint = ComplaintView._lock(Complaint.objects.filter(pk=complaint_id))
            if complaint.society_id not in managed_societies(scope):
                if row.uploaded_by_id != actor.pk:
                    raise Http404
                if complaint.status not in OPEN:
                    raise Conflict(Constants.complaint_wrong_state)
            row.removed_at, row.removed_by = timezone.now(), actor
            row.save()
            record(complaint, "file_removed", actor)
        return success_response(self.data_remove)

    def download_extract(self, token: str):
        claim = read_token(SALT, token)
        user = User.objects.filter(pk=claim["user"], is_active=True).first()
        if user is None:
            raise Http404
        # Asked again: access may have ended since the link was made.
        row = _visible_file(build_scope(user), user, claim["file"])
        suffix = row.file.name.rsplit(".", 1)[-1]
        kind = {"pdf": PDF, "png": PNG}.get(suffix, "image/jpeg")
        return download(row.file, f"complaint-{row.pk}.{suffix}", kind)
