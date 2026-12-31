import uuid

from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError

from smly_apps.access.permission_registry import Perm
from smly_apps.accounts.models import User
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.files import IMAGES, LINK_SECONDS, PDF, PNG, check_upload, download, make_token, read_token
from smly_apps.common.images import without_metadata
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope, build_scope
from smly_apps.meetings.access import managed, visible_meetings
from smly_apps.meetings.models import Meeting, MeetingFile, MeetingInvitee
from smly_apps.meetings.notices import tell
from smly_apps.meetings.tasks import AHEAD
from smly_apps.organizations.dates import zone_of
from smly_apps.residents.models import Occupancy
from smly_apps.units.views.common import lock_society

SALT = "meeting-file"
MAX_FILES = 5
MAX_BYTES = 10 * 1024 * 1024
COLUMNS = {
    "id": "meetingId",
    "society_id": "societyId",
    "title": "title",
    "place": "place",
    "starts_at": "startsAt",
    "ends_at": "endsAt",
    "cancelled_at": "cancelledAt",
    "minutes_published_at": "minutesPublishedAt",
}
# A change to one of these is worth telling the invited about.
NEWS = ("title", "agenda", "place", "starts_at", "ends_at")


def _audit(action: str, meeting: Meeting, actor, values: dict | None = None) -> None:
    record_audit(
        action=f"meeting_{action}", entity=meeting, actor=actor, new_values=values,
        organization_id=meeting.organization_id, society_id=meeting.society_id,
    )


def _locked(scope: TenantScope, meeting_id: int) -> Meeting:
    """For whoever runs the society's meetings. Call inside a transaction."""
    meeting = (
        Meeting.objects.select_for_update(of=("self",), no_key=True)
        .select_related("society__organization")
        .filter(pk=meeting_id, society_id__in=managed(scope)).first()
    )
    if meeting is None:
        raise Http404
    return meeting


def _open(meeting: Meeting) -> Meeting:
    if meeting.cancelled_at:
        raise Conflict("This meeting is cancelled")
    if meeting.minutes_published_at:
        raise Conflict("The minutes are published. Add an amendment instead")
    return meeting


def _local(values: dict, zone) -> None:
    for name in ("starts_at", "ends_at"):
        if values.get(name) and values[name].tzinfo is None:
            values[name] = values[name].replace(tzinfo=zone)


def _check_times(starts_at, ends_at, new_start: bool) -> None:
    if ends_at and ends_at <= starts_at:
        raise ValidationError({"ends_at": "The end must be after the start"})
    if new_start and starts_at <= timezone.now():
        raise ValidationError({"starts_at": "Give a time in the future"})


def _invited(society_id: int, all_residents: bool, resident_ids: list) -> set:
    current = Occupancy.objects.filter(
        society_id=society_id, end_date__isnull=True, resident__is_active=True
    )
    if all_residents:
        found = set(current.values_list("resident_id", flat=True))
        if not found:
            raise ValidationError({"all_residents": "The society has no current residents"})
        return found
    wanted = set(resident_ids)
    if not wanted:
        raise ValidationError({"resident_ids": "Choose who is invited, or all residents"})
    found = set(current.filter(resident_id__in=wanted).values_list("resident_id", flat=True))
    if found != wanted:
        raise ValidationError({"resident_ids": "Only current residents of this society can be invited"})
    return found


def _add_invitees(meeting: Meeting, resident_ids) -> None:
    MeetingInvitee.objects.bulk_create(
        MeetingInvitee(
            society_id=meeting.society_id, organization_id=meeting.organization_id, meeting=meeting,
            resident_id=pk,
        )
        for pk in sorted(resident_ids)
    )


def _reminded(starts_at):
    """Set when the invitation or notice is already within the reminder's day."""
    now = timezone.now()
    return now if starts_at <= now + AHEAD else None


class MeetingView:
    data_get = "Data fetched successfully"
    data_create = "Meeting called successfully"
    data_update = "Meeting updated successfully"
    data_cancel = "Meeting cancelled"
    data_minutes = "Minutes saved"
    data_publish = "Minutes published"
    data_amend = "Amendment added"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user):
        queryset = apply_list_params(
            visible_meetings(scope, user).order_by("-starts_at", "-pk"), params,
            search_fields=("title",), date_field="starts_at__date",
        )
        found, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(found, COLUMNS, params.values), **meta})

    def get_extract(self, scope: TenantScope, user, meeting_id: int):
        meeting = visible_meetings(scope, user).filter(pk=meeting_id).first()
        if meeting is None:
            raise Http404
        return success_response(self.data_get, self._data(meeting, scope))

    def create_extract(self, params: dict, scope: TenantScope, actor):
        values = dict(params)
        society_id = values.pop("society_id")
        resident_ids = values.pop("resident_ids")
        if society_id not in managed(scope):
            raise Http404
        with transaction.atomic():
            society = lock_society(scope, society_id)
            _local(values, zone_of(society))
            _check_times(values["starts_at"], values["ends_at"], new_start=True)
            invited = _invited(society.pk, values["all_residents"], resident_ids)
            if Meeting.objects.filter(
                society=society, title__iexact=values["title"], starts_at=values["starts_at"],
                cancelled_at__isnull=True,
            ).exists():
                raise Conflict("This meeting is already called for that time")
            meeting = Meeting.objects.create(
                society=society, created_by=actor, reminded_at=_reminded(values["starts_at"]), **values
            )
            _add_invitees(meeting, invited)
            _audit("called", meeting, actor, {"title": meeting.title, "invited": len(invited)})
            tell(meeting, "invited", "Meeting")
        return success_response(self.data_create, self._data(meeting, scope), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, meeting_id: int):
        changes = dict(changes)
        resident_ids = changes.pop("resident_ids", None)
        if resident_ids is not None:
            # Naming people replaces an earlier "all residents", unless that is asked for too.
            changes.setdefault("all_residents", False)
        with transaction.atomic():
            meeting = _open(_locked(scope, meeting_id))
            _local(changes, zone_of(meeting.society))
            changed = [n for n, v in changes.items() if getattr(meeting, n) != v]
            started = meeting.starts_at <= timezone.now()
            if started and set(changed) & set(NEWS):
                raise Conflict("This meeting has started. Its details can no longer change")
            for name in changed:
                setattr(meeting, name, changes[name])
            _check_times(meeting.starts_at, meeting.ends_at, new_start="starts_at" in changed)
            if "starts_at" in changed:
                meeting.reminded_at = _reminded(meeting.starts_at)
            added, removed = set(), []
            if resident_ids is not None or changes.get("all_residents"):
                invited = _invited(meeting.society_id, meeting.all_residents, resident_ids or [])
                already = set(meeting.invitees.values_list("resident_id", flat=True))
                added = invited - already
                gone = meeting.invitees.exclude(resident_id__in=invited)
                removed = list(gone.values_list("resident_id", flat=True))
                gone.delete()
                _add_invitees(meeting, added)
            meeting.save()
            if changed or added or removed:
                _audit("changed", meeting, actor, {"fields": changed, "added": len(added), "removed": len(removed)})
            if set(changed) & set(NEWS):
                before = set(meeting.invitees.values_list("resident_id", flat=True)) - added
                tell(meeting, "changed", "Meeting changed", before)
            # Nobody is called to, or withdrawn from, a meeting that has already started.
            if added and not started:
                tell(meeting, "invited", "Meeting", added)
            if removed and not started:
                tell(meeting, "removed", "Meeting invitation withdrawn", removed)
        return success_response(self.data_update, self._data(meeting, scope))

    def cancel_extract(self, scope: TenantScope, actor, meeting_id: int):
        with transaction.atomic():
            meeting = _open(_locked(scope, meeting_id))
            meeting.cancelled_at = timezone.now()
            meeting.save(update_fields=["cancelled_at", "updated_at"])
            _audit("cancelled", meeting, actor)
            if meeting.starts_at > meeting.cancelled_at:
                tell(meeting, "cancelled", "Meeting cancelled")
        return success_response(self.data_cancel, self._data(meeting, scope))

    def minutes_extract(self, params: dict, scope: TenantScope, actor, meeting_id: int):
        with transaction.atomic():
            meeting = _open(_locked(scope, meeting_id))
            meeting.minutes = params["minutes"]
            meeting.save(update_fields=["minutes", "updated_at"])
            _audit("minutes_saved", meeting, actor)
        return success_response(self.data_minutes, self._data(meeting, scope))

    def publish_extract(self, scope: TenantScope, actor, meeting_id: int):
        with transaction.atomic():
            meeting = _open(_locked(scope, meeting_id))
            if not meeting.minutes:
                raise Conflict("Write the minutes first")
            if meeting.starts_at > timezone.now():
                raise Conflict("The meeting has not started")
            meeting.minutes_published_at = timezone.now()
            meeting.save(update_fields=["minutes_published_at", "updated_at"])
            _audit("minutes_published", meeting, actor)
            tell(meeting, "minutes", "Minutes published")
        return success_response(self.data_publish, self._data(meeting, scope))

    def amend_extract(self, params: dict, scope: TenantScope, actor, meeting_id: int):
        with transaction.atomic():
            meeting = _locked(scope, meeting_id)
            if not meeting.minutes_published_at:
                raise Conflict("The minutes are not published. Edit them instead")
            meeting.amendments = [*meeting.amendments, {"note": params["note"], "at": timezone.now().isoformat()}]
            meeting.save(update_fields=["amendments", "updated_at"])
            _audit("minutes_amended", meeting, actor)
            tell(meeting, "minutes", "Minutes amended")
        return success_response(self.data_amend, self._data(meeting, scope))

    @staticmethod
    def _data(meeting: Meeting, scope: TenantScope) -> dict:
        runs = meeting.society_id in managed(scope)
        data = map_rows(list(Meeting.objects.filter(pk=meeting.pk).values(*COLUMNS)), COLUMNS)[0]
        data["agenda"], data["allResidents"] = meeting.agenda, meeting.all_residents
        # A draft of the minutes is for those who run the meeting.
        data["minutes"] = meeting.minutes if runs or meeting.minutes_published_at else ""
        data["amendments"] = meeting.amendments
        data["files"] = [
            {"fileId": f.pk, "name": f.name, "contentType": f.content_type, "size": f.size}
            for f in meeting.files.filter(removed_at__isnull=True).order_by("pk")
        ]
        # Residents are not shown who else was asked.
        data["invitees"] = [
            {"residentId": pk, "name": name}
            for pk, name in meeting.invitees.annotate(name=Subquery(
                Occupancy.objects.filter(resident=OuterRef("resident")).order_by("-pk").values("entered_name")[:1]
            )).order_by("name", "pk").values_list("resident_id", "name")
        ] if runs else []
        return data


class MeetingFileView:
    data_add = "File attached"
    data_remove = "File removed"
    data_link = "Link created"

    def add_extract(self, upload, scope: TenantScope, actor, meeting_id: int):
        if not scope.restrict_to_permissions((Perm.meeting_manage,)).grants:
            raise PermissionDenied()
        content_type, suffix, name = check_upload(upload, (PDF, *IMAGES), max_bytes=MAX_BYTES)
        with transaction.atomic():
            meeting = _locked(scope, meeting_id)
            if meeting.cancelled_at:
                raise Conflict("This meeting is cancelled")
            if meeting.files.filter(removed_at__isnull=True).count() >= MAX_FILES:
                raise Conflict(f"A meeting can have at most {MAX_FILES} files")
            upload.name = f"{uuid.uuid4().hex}{suffix}"
            if content_type in IMAGES:
                stored = without_metadata(upload)
                stored.name, upload = upload.name, stored
            row = MeetingFile.objects.create(
                society_id=meeting.society_id, organization_id=meeting.organization_id, meeting=meeting,
                file=upload, name=name, content_type=content_type, size=upload.size, uploaded_by=actor,
            )
            _audit("file_added", meeting, actor, {"file": name})
            if meeting.minutes_published_at:
                tell(meeting, "minutes", "Meeting file added")
        data = {"fileId": row.pk, "name": name, "contentType": content_type, "size": row.size}
        return success_response(self.data_add, data, status.HTTP_201_CREATED)

    def remove_extract(self, scope: TenantScope, actor, meeting_id: int, file_id: int):
        with transaction.atomic():
            meeting = _locked(scope, meeting_id)
            row = meeting.files.filter(pk=file_id, removed_at__isnull=True).first()
            if row is None:
                raise Http404
            # Published minutes are the record, so the papers they were published with stay.
            if meeting.minutes_published_at and row.created_at <= meeting.minutes_published_at:
                raise Conflict("The minutes are published, so files stay")
            row.removed_at = timezone.now()
            row.save(update_fields=["removed_at", "updated_at"])
            _audit("file_removed", meeting, actor, {"file": row.name})
        return success_response(self.data_remove)

    def link_extract(self, scope: TenantScope, user, meeting_id: int, file_id: int):
        row = self._visible(scope, user, file_id)
        if row.meeting_id != meeting_id:
            raise Http404
        token = make_token(SALT, {"file": row.pk, "user": user.pk})
        data = {"url": f"/api/v1/meetings/meeting-files/{token}/", "expiresIn": LINK_SECONDS}
        return success_response(self.data_link, data)

    def download_extract(self, token: str) -> FileResponse:
        claim = read_token(SALT, token)
        user = User.objects.filter(pk=claim["user"], is_active=True).first()
        if user is None:
            raise Http404
        # Asked again: access may have ended since the link was made.
        row = self._visible(build_scope(user), user, claim["file"])
        suffix = row.file.name.rsplit(".", 1)[-1]
        content_type = {"pdf": PDF, "png": PNG}.get(suffix, "image/jpeg")
        return download(row.file, row.name, content_type)

    @staticmethod
    def _visible(scope: TenantScope, user, file_id: int) -> MeetingFile:
        row = MeetingFile.objects.filter(pk=file_id, removed_at__isnull=True).first()
        if row is None or not visible_meetings(scope, user).filter(pk=row.meeting_id).exists():
            raise Http404
        return row
