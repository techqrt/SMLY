from django.utils import timezone

from smly_apps.audit.writer import record_audit
from smly_apps.common.mapper import map_rows
from smly_apps.common.names import known_as
from smly_apps.common.tenancy import TenantScope
from smly_apps.community.access import audience_of, full_societies
from smly_apps.community.models import EventReply, Post, PostFile
from smly_apps.notifications.events import publish
from smly_apps.notifications.models import Notification, NotificationDelivery
from smly_apps.residents.access import current_occupancies
from smly_apps.residents.models import Occupancy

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
    "edited_at": "editedAt",
}
# Residents never see account names (ADR 035).
STAFF_COLUMNS = {**COLUMNS, "published_by_id": "publishedBy"}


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
    names = publisher_names(found.values())
    result = []
    for pk in ids:
        row = found[pk]
        row["published_by_id"] = names[row["society_id"], row["published_by_id"]]
        columns = STAFF_COLUMNS if row["society_id"] in full else COLUMNS
        data = map_rows([{name: row[name] for name in columns}], columns, values)[0]
        if not values:
            data["files"] = files.get(pk, [])
            data["myReplies"] = replies.get(pk, [])
        result.append(data)
    return result


def publisher_names(found) -> dict:
    """{(society id, user id): the name that society typed}."""
    people: dict = {}
    for row in found:
        people.setdefault(row["society_id"], set()).add(row["published_by_id"])
    return {
        (society, user): known[0]
        for society, users in people.items()
        for user, known in known_as(society, users).items()
    }


def record(post: Post, action: str, actor, old: dict | None = None, new: dict | None = None) -> None:
    record_audit(
        action=f"community_{action}", entity=post, actor=actor, old_values=old, new_values=new,
        organization_id=post.organization_id, society_id=post.society_id,
    )


def tell(post: Post, what: str, title: str, users: list | None = None, body: str = "") -> None:
    """Inside the transaction. The sweep sends it, so a large society is not one call per person."""
    publish(
        f"{post.kind}_{what}",
        {"postId": post.pk, "kind": post.kind, "societyId": post.society_id},
        [], users=audience_of(post) if users is None else users, title=title[:150],
        body=body or post.body, queue=False,
    )


def concerned(post: Post) -> list:
    """Who hears of a change: the audience if it was announced, else the flats that replied."""
    if post.notified:
        return audience_of(post)
    flats = EventReply.objects.filter(event=post).values("flat_id")
    return list(set(
        Occupancy.objects.filter(flat_id__in=flats, end_date__isnull=True, resident__is_active=True)
        .values_list("resident__user_id", flat=True)
    ))


def messages(society_id: int, **of):
    """Inbox entries about one post or poll: `postId=` or `pollId=`."""
    return Notification.objects.filter(
        society_id=society_id, **{f"data__{name}": value for name, value in of.items()}
    )


def retract(found, hide: bool = True) -> None:
    """Stops what is still unsent and, with `hide`, takes the entries out of the inbox."""
    NotificationDelivery.objects.filter(
        notification__in=found, status=NotificationDelivery.Status.QUEUED
    ).update(status=NotificationDelivery.Status.SKIPPED, reason="Withdrawn", updated_at=timezone.now())
    if hide:
        found.update(hidden_at=timezone.now())


def started(post: Post) -> bool:
    return post.starts_at is not None and post.starts_at <= timezone.now()


def over(post: Post) -> bool:
    return post.ends_at is not None and post.ends_at <= timezone.now()
