"""Announcements, notices and events. The kind comes from the path, never from the client."""
from dataclasses import asdict

from django.db import transaction
from django.db.models import Max
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.community.access import audience_of, visible_posts
from smly_apps.community.models import Post
from smly_apps.community.views.common import (
    concerned,
    messages,
    over,
    record,
    retract,
    rows,
    started,
    tell,
)
from smly_apps.organizations.dates import local_time, today, zone_of
from smly_apps.units.models import Wing
from smly_apps.units.views.common import lock_society
from smly_apps.visitors.views.common import request_digest

Kind = Post.Kind
CONTENT = frozenset({"title", "body", "place", "starts_at", "ends_at"})
ORDER = {
    Kind.ANNOUNCEMENT: ("-pinned", "-created_at", "-pk"),
    Kind.NOTICE: ("-number",),
    Kind.EVENT: ("-starts_at", "-pk"),
}


def checked_wings(society_id: int, wing_ids: list) -> list:
    wanted = sorted(set(wing_ids))
    if Wing.objects.filter(pk__in=wanted, society_id=society_id).count() != len(wanted):
        raise Http404
    return wanted


def _check_shows_until(value, society) -> None:
    if value and value < today(society):
        raise ValidationError({"shows_until": "This date has passed"})


def _check_times(starts_at, ends_at) -> None:
    if ends_at <= starts_at:
        raise ValidationError({"ends_at": "The end must be after the start"})


class PostView:
    data_get = "Data fetched successfully"
    data_create = "Published"
    data_repeat = "Already published"
    data_update = "Updated successfully"
    data_delete = "Removed"
    data_cancel = "Event cancelled"

    def __init__(self, kind: str) -> None:
        self.kind = kind

    def get_all_extract(self, params: GetAll, scope: TenantScope, user):
        queryset = apply_list_params(
            visible_posts(scope, user, self.kind).order_by(*ORDER[self.kind]),
            params, search_fields=("title", "body"),
        )
        found, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": rows(found, scope, user, params.values), **meta})

    def get_extract(self, scope: TenantScope, user, post_id: int):
        if not visible_posts(scope, user, self.kind).filter(pk=post_id).exists():
            raise Http404
        return success_response(self.data_get, rows([post_id], scope, user)[0])

    def create_extract(self, params, key: str, scope: TenantScope, actor):
        """`scope` is narrowed to who may publish. A repeated `Idempotency-Key` publishes once."""
        values = asdict(params)
        notify, society_id = values.pop("notify"), values.pop("society_id")
        digest = request_digest(key, params) if key else ""
        with transaction.atomic():
            society = lock_society(scope, society_id)
            if key:
                earlier = Post.objects.filter(
                    society=society, kind=self.kind, published_by=actor, idempotency_key=key
                ).first()
                if earlier:
                    if earlier.request_hash != digest:
                        raise Conflict(Constants.request_key_reused)
                    return success_response(self.data_repeat, rows([earlier.pk], scope, actor)[0])
            values["wing_ids"] = checked_wings(society.pk, values["wing_ids"])
            _check_shows_until(values.get("shows_until"), society)
            if self.kind == Kind.EVENT:
                for name in ("starts_at", "ends_at"):
                    values[name] = local_time(values[name], society)
                _check_times(values["starts_at"], values["ends_at"])
                if values["starts_at"] <= timezone.now():
                    raise ValidationError({"starts_at": "Give a time in the future"})
            if self.kind == Kind.NOTICE:
                last = Post.objects.filter(society=society, kind=self.kind).aggregate(n=Max("number"))["n"]
                values["number"] = (last or 0) + 1
            post = Post.objects.create(
                society=society, kind=self.kind, published_by=actor, notified=notify,
                idempotency_key=key, request_hash=digest, **values,
            )
            record(post, "post_published", actor, new={"kind": self.kind, "title": post.title})
            if notify:
                tell(post, "published", post.title)
        return success_response(self.data_create, rows([post.pk], scope, actor)[0], status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, post_id: int):
        notify = changes.pop("notify", False)
        with transaction.atomic():
            post = self.locked(scope, post_id)
            if "wing_ids" in changes:
                changes["wing_ids"] = checked_wings(post.society_id, changes["wing_ids"])
            if changes.get("shows_until") != post.shows_until:
                _check_shows_until(changes.get("shows_until"), post.society)
            if self.kind == Kind.EVENT:
                self._check_new_times(changes, post)
            old = {name: getattr(post, name) for name, value in changes.items() if getattr(post, name) != value}
            if old:
                for name in old:
                    setattr(post, name, changes[name])
                if old.keys() & CONTENT:
                    post.edited_at = timezone.now()
                post.save(update_fields=[*old, "edited_at", "updated_at"])
                record(
                    post, "post_updated", actor,
                    old={name: str(value) for name, value in old.items()},
                    new={name: str(changes[name]) for name in old},
                )
                self._pass_on(post, old.keys(), notify)
        return success_response(self.data_update, rows([post.pk], scope, actor)[0])

    @staticmethod
    def _check_new_times(changes: dict, post: Post) -> None:
        for name in ("starts_at", "ends_at"):
            if name in changes:
                changes[name] = local_time(changes[name], post.society)
        moved = [n for n in ("starts_at", "ends_at") if n in changes and changes[n] != getattr(post, n)]
        if (moved or changes.get("place", post.place) != post.place) and over(post):
            raise Conflict(Constants.community_event_over)
        _check_times(changes.get("starts_at", post.starts_at), changes.get("ends_at", post.ends_at))
        for name in moved:
            if changes[name] <= timezone.now():
                raise ValidationError({name: "Give a time in the future"})

    def _pass_on(self, post: Post, changed, notify: bool) -> None:
        if "wing_ids" in changed:
            # Those it is no longer addressed to.
            retract(messages(post.society_id, postId=post.pk).exclude(user_id__in=audience_of(post)))
        if changed & {"title", "body"}:
            # What has not been sent yet must not carry the old words.
            messages(post.society_id, postId=post.pk).filter(event=f"{post.kind}_published").update(
                title=post.title[:150], body=post.body[:300]
            )
        if self.kind == Kind.EVENT and changed & {"starts_at", "ends_at", "place"}:
            when = f"{post.starts_at.astimezone(zone_of(post.society)):%d %b %Y, %H:%M}"
            where = f" at {post.place}" if post.place else ""
            tell(post, "updated", f"Changed: {post.title}", concerned(post), f"Now {when}{where}")
        elif notify and changed & {*CONTENT, "wing_ids"}:
            tell(post, "updated", f"Updated: {post.title}")

    def remove_extract(self, scope: TenantScope, actor, post_id: int):
        with transaction.atomic():
            post = self.locked(scope, post_id)
            event = self.kind == Kind.EVENT
            if event and over(post):
                raise Conflict(Constants.community_event_over)
            post.removed_at = timezone.now()
            post.save(update_fields=["removed_at", "updated_at"])
            record(post, "post_removed", actor)
            # A cancelled event stays in view, so its entries stay too.
            retract(messages(post.society_id, postId=post.pk), hide=not event)
            if event and not started(post):
                tell(post, "cancelled", f"Cancelled: {post.title}", concerned(post))
        message = self.data_cancel if event else self.data_delete
        return success_response(message, rows([post.pk], scope, actor)[0])

    def locked(self, scope: TenantScope, post_id: int) -> Post:
        """A post the caller may still change."""
        post = (
            Post.objects.select_for_update(of=("self",))
            .select_related("society__organization")
            .filter(pk=post_id, kind=self.kind, society_id__in=scope.society_ids)
            .first()
        )
        if post is None:
            raise Http404
        if post.removed_at:
            raise Conflict(Constants.community_post_removed)
        return post
