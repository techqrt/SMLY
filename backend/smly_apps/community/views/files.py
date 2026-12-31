"""Attachments on a post: private, opened through a short-lived link."""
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
from smly_apps.community.access import visible_posts
from smly_apps.community.models import Post, PostFile
from smly_apps.community.views.common import record
from smly_apps.community.views.posts import PostView

SALT = "community-file"
MAX_FILES = 5


def _visible_file(scope: TenantScope, user, file_id: int) -> PostFile:
    row = PostFile.objects.filter(pk=file_id, removed_at__isnull=True).select_related("post").first()
    if row is None or not visible_posts(scope, user, row.post.kind).filter(pk=row.post_id).exists():
        raise Http404
    return row


class PostFileView:
    data_add = "File attached"
    data_remove = "File removed"
    data_link = "Link created"

    def add_extract(self, upload, scope: TenantScope, actor, kind: str, post_id: int):
        content_type, suffix, name = check_upload(upload, (PDF, *IMAGES))
        with transaction.atomic():
            post = PostView(kind).locked(scope, post_id)
            if post.files.filter(removed_at__isnull=True).count() >= MAX_FILES:
                raise Conflict(Constants.community_file_limit)
            upload.name = f"{uuid.uuid4().hex}{suffix}"
            row = PostFile.objects.create(
                post=post, file=upload, name=name, content_type=content_type, size=upload.size,
                uploaded_by=actor,
            )
            record(post, "file_added", actor, new={"file": name})
        data = {"fileId": row.pk, "name": name, "contentType": content_type, "size": row.size}
        return success_response(self.data_add, data, status.HTTP_201_CREATED)

    def remove_extract(self, scope: TenantScope, actor, kind: str, post_id: int, file_id: int):
        with transaction.atomic():
            post = PostView(kind).locked(scope, post_id)
            row = post.files.filter(pk=file_id, removed_at__isnull=True).first()
            if row is None:
                raise Http404
            row.removed_at = timezone.now()
            row.save(update_fields=["removed_at", "updated_at"])
            post.edited_at = timezone.now()
            post.save(update_fields=["edited_at", "updated_at"])
            record(post, "file_removed", actor, old={"file": row.name})
        return success_response(self.data_remove)

    def link_extract(self, scope: TenantScope, user, kind: str, post_id: int, file_id: int):
        row = _visible_file(scope, user, file_id)
        if row.post_id != post_id or row.post.kind != Post.Kind(kind):
            raise Http404
        token = make_token(SALT, {"file": row.pk, "user": user.pk})
        data = {"url": f"/api/v1/community/community-files/{token}/", "expiresIn": LINK_SECONDS}
        return success_response(self.data_link, data)

    def download_extract(self, token: str):
        claim = read_token(SALT, token)
        user = User.objects.filter(pk=claim["user"], is_active=True).first()
        if user is None:
            raise Http404
        # Asked again: access may have ended since the link was made.
        row = _visible_file(build_scope(user), user, claim["file"])
        suffix = row.file.name.rsplit(".", 1)[-1]
        content_type = {"pdf": PDF, "png": PNG}.get(suffix, "image/jpeg")
        return download(row.file, row.name, content_type)
