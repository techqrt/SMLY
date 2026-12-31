from django.conf import settings
from django.db import models
from django.db.models import Q

from smly_apps.common.models import TimeStampedModel
from smly_apps.common.tenancy import SocietyScopedModel


class Post(SocietyScopedModel):
    """An announcement, a notice or an event: they differ by a few fields only."""

    class Kind(models.TextChoices):
        ANNOUNCEMENT = "announcement"
        NOTICE = "notice"
        EVENT = "event"

    kind = models.CharField(max_length=12, choices=Kind.choices)
    title = models.CharField(max_length=150)
    body = models.TextField(max_length=5000)
    wing_ids = models.JSONField(default=list, blank=True)
    """Empty means the whole society."""
    number = models.PositiveIntegerField(null=True, blank=True)
    """Notices only, counted per society."""
    pinned = models.BooleanField(default=False)
    shows_until = models.DateField(null=True, blank=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    place = models.CharField(max_length=150, blank=True, default="")
    notified = models.BooleanField(default=False)
    edited_at = models.DateTimeField(null=True, blank=True)
    """Last change to what a reader sees, after publishing."""
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    request_hash = models.CharField(max_length=64, blank=True, default="")
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    removed_at = models.DateTimeField(null=True, blank=True)
    """Removed, or for an event cancelled."""

    class Meta:
        db_table = "community_posts"
        constraints = [
            models.UniqueConstraint(
                fields=["society", "number"], condition=Q(kind="notice"), name="community_posts_notice_number"
            ),
            models.UniqueConstraint(
                fields=["society", "kind", "published_by", "idempotency_key"],
                condition=~Q(idempotency_key=""), name="community_posts_key",
            ),
        ]
        indexes = [models.Index(fields=["society", "kind", "-created_at"], name="community_posts_list")]


def community_path(row: "PostFile", filename: str) -> str:
    return f"community/{row.post.society_id}/{filename}"


class PostFile(TimeStampedModel):
    post = models.ForeignKey(Post, on_delete=models.PROTECT, related_name="files")
    file = models.FileField(upload_to=community_path, max_length=200)
    name = models.CharField(max_length=150)
    content_type = models.CharField(max_length=50)
    size = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "community_post_files"


class EventReply(TimeStampedModel):
    """One answer per flat, so two family members are not counted twice."""

    event = models.ForeignKey(Post, on_delete=models.PROTECT, related_name="replies")
    flat = models.ForeignKey("units.Flat", on_delete=models.PROTECT, related_name="+")
    coming = models.BooleanField()
    people = models.PositiveSmallIntegerField(default=0)
    replied_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "community_event_replies"
        constraints = [models.UniqueConstraint(fields=["event", "flat"], name="community_replies_one_per_flat")]


class Poll(SocietyScopedModel):
    class Voters(models.TextChoices):
        OWNERS = "owners"
        RESIDENTS = "residents"

    question = models.CharField(max_length=200)
    details = models.TextField(max_length=2000, blank=True, default="")
    wing_ids = models.JSONField(default=list, blank=True)
    """Empty means the whole society."""
    voters = models.CharField(max_length=10, choices=Voters.choices)
    closes_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)
    """Set when closed by hand before its time."""
    close_reason = models.CharField(max_length=300, blank=True, default="")
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    """A mistaken poll: residents no longer see it."""
    withdrawn_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    withdraw_reason = models.CharField(max_length=300, blank=True, default="")
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    request_hash = models.CharField(max_length=64, blank=True, default="")
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "polls"
        constraints = [
            models.UniqueConstraint(
                fields=["society", "published_by", "idempotency_key"],
                condition=~Q(idempotency_key=""), name="polls_key",
            )
        ]
        indexes = [models.Index(fields=["society", "-created_at"], name="polls_list")]


class PollOption(models.Model):
    """The count is kept here. No row ties a voter to a choice."""

    poll = models.ForeignKey(Poll, on_delete=models.PROTECT, related_name="options")
    text = models.CharField(max_length=150)
    position = models.PositiveSmallIntegerField()
    votes = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "poll_options"


class PollBallot(TimeStampedModel):
    """That a flat has voted, not what it chose."""

    poll = models.ForeignKey(Poll, on_delete=models.PROTECT, related_name="ballots")
    flat = models.ForeignKey("units.Flat", on_delete=models.PROTECT, related_name="+")
    voted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "poll_ballots"
        constraints = [models.UniqueConstraint(fields=["poll", "flat"], name="poll_ballots_one_per_flat")]
