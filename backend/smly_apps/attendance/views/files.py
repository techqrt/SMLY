"""Worker photos: private, opened only through a short-lived link."""
import uuid

from django.db import transaction
from django.http import FileResponse, Http404
from rest_framework import status

from smly_apps.accounts.models import User
from smly_apps.attendance.access import WORKERS, managed, open_societies, own_flats, visible_workers
from smly_apps.attendance.models import DomesticWorker, WorkerFlat
from smly_apps.attendance.views.workers import audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.files import IMAGES, LINK_SECONDS, check_upload, download, make_token, read_token
from smly_apps.common.images import without_metadata
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope, build_scope

SALT = "attendance-file"


class WorkerPhotoView:
    data_photo = "Photo saved"
    data_link = "Link created"
    data_removed = "Photo removed"

    def remove_extract(self, scope: TenantScope, actor, worker_id: int):
        with transaction.atomic():
            worker = (
                DomesticWorker.objects.select_for_update(no_key=True)
                .filter(society_id__in=open_societies(managed(scope), WORKERS), pk=worker_id).first()
            )
            if worker is None or not worker.photo:
                raise Http404
            # The file itself stays in private storage, with nothing pointing at it.
            worker.photo = ""
            worker.save(update_fields=["photo", "updated_at"])
            audit("worker_photo_removed", worker, actor)
        return success_response(self.data_removed, {"hasPhoto": False})

    def add_extract(self, upload, scope: TenantScope, actor, worker_id: int):
        _, suffix, _ = check_upload(upload, IMAGES)
        upload = without_metadata(upload, "photo")
        with transaction.atomic():
            found = visible_workers(scope, actor).filter(pk=worker_id).values("pk")
            worker = DomesticWorker.objects.select_for_update(no_key=True).filter(pk__in=found).first()
            if worker is None:
                raise Http404
            admin = worker.society_id in managed(scope)
            employs = WorkerFlat.objects.filter(
                worker=worker, flat_id__in=own_flats(scope, actor), ended_at__isnull=True
            ).exists()
            if not (admin or employs):
                raise Http404
            # Other flats rely on the photo, so only an admin changes one.
            if worker.photo and not admin:
                raise Conflict("This worker already has a photo")
            upload.name = f"{uuid.uuid4().hex}{suffix}"
            worker.photo = upload
            worker.save()
            audit("worker_photo_saved", worker, actor, {"size": upload.size})
        return success_response(self.data_photo, {"hasPhoto": True}, status.HTTP_201_CREATED)

    def link_extract(self, scope: TenantScope, user, worker_id: int):
        worker = visible_workers(scope, user).filter(pk=worker_id).first()
        if worker is None or not worker.photo:
            raise Http404
        token = make_token(SALT, {"worker": worker.pk, "user": user.pk})
        data = {"url": f"/api/v1/attendance/files/{token}/", "expiresIn": LINK_SECONDS}
        return success_response(self.data_link, data)

    def download_extract(self, token: str) -> FileResponse:
        claim = read_token(SALT, token)
        user = User.objects.filter(pk=claim["user"], is_active=True).first()
        if user is None:
            raise Http404
        # Asked again: access may have ended since the link was made.
        worker = visible_workers(build_scope(user), user).filter(pk=claim["worker"]).first()
        if worker is None or not worker.photo:
            raise Http404
        suffix = worker.photo.name.rsplit(".", 1)[-1]
        content_type = "image/png" if suffix == "png" else "image/jpeg"
        return download(worker.photo, f"worker-{worker.pk}.{suffix}", content_type)
