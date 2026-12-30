from django.utils import timezone

from smly_apps.audit.writer import record_audit
from smly_apps.common.mapper import map_rows
from smly_apps.common.tenancy import TenantScope
from smly_apps.community.access import audience_of, full_societies
from smly_apps.community.models import EventReply, Post, PostFile
from smly_apps.notifications.events import publish
from smly_apps.residents.access import current_occupancies

COLUMNS = {
    "id": "postId",
    "society_id": "societyId",
    "number": "number",
    "title": "title",
    "body": "body",
    "wing_ids": "wingIds",
    "pinned": "pinned",
    "shows_until": "showsUntil",
    "starts_at": "startsAt",
    "ends_at": "endsAt",
    "place": "place",
    "created_at": "createdAt",
    "removed_at": "removedAt",
}
# Residents never see account names (ADR 035).
STAFF_COLUMNS = {**COLUMNS, "published_by__name": "publishedBy"}


def rows(ids: list, scope: TenantScope, user, values: str = "") -> list:
    full = full_societies(scope)
    found = {r["id"]: r for r in Post.objects.filter(pk__in=ids).values(*STAFF_COLUMNS)}
    files: dict = {}
    replies: dict = {}
    if not values:
        for row in PostFile.objects.filter(post_id__in=ids, removed_at__isnull=True).order_by("pk"):
            files.setdefault(row.post_id, []).append(
                {"fileId": row.pk, "name": row.name, "contentType": row.content_type, "size": row.size}
            )
        own = current_occupancies(user, scope.society_ids).values("flat_id")
        for row in EventReply.objects.filter(event_id__in=ids, flat_id__in=own).order_by("flat_id"):
            replies.setdefault(row.event_id, []).append(
                {"flatId": row.flat_id, "coming": row.coming, "people": row.people}
            )
    result = []
    for pk in ids:
        row = found[pk]
        columns = STAFF_COLUMNS if row["society_id"] in full else COLUMNS
        data = map_rows([{name: row[name] for name in columns}], columns, values)[0]
        if not values:
            data["files"] = files.get(pk, [])
            data["myReplies"] = replies.get(pk, [])
        result.append(data)
    return result


def record(post: Post, action: str, actor, old: dict | None = None, new: dict | None = None) -> None:
    record_audit(
        action=f"community_{action}", entity=post, actor=actor, old_values=old, new_values=new,
        organization_id=post.organization_id, society_id=post.society_id,
    )


def tell(post: Post, what: str, title: str) -> None:
    """Inside the transaction. The sweep sends it, so a large society is not one call per person."""
    publish(
        f"{post.kind}_{what}",
        {"postId": post.pk, "kind": post.kind, "societyId": post.society_id},
        [], users=audience_of(post), title=title[:150], body=post.body, queue=False,
    )


def started(post: Post) -> bool:
    return post.starts_at is not None and post.starts_at <= timezone.now()
