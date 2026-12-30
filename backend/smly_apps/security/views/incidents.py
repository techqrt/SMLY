import datetime as dt
import hashlib
import json

from django.db import transaction
from django.db.models import Max
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.files import IMAGES, check_upload
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.notifications.events import publish_guard
from smly_apps.organizations.dates import local_time
from smly_apps.organizations.views.common import apply_changes
from smly_apps.security.dataclasses.request import CreateIncidentRequest, HidePhotoRequest, ResolveRequest
from smly_apps.security.models import Incident, IncidentPhoto
from smly_apps.security.views.common import (
    audit,
    find_gate,
    managed,
    signed_link,
    stored_name,
)
from smly_apps.units.views.common import lock_society

MAX_PHOTOS = 5
FAST_CLOCK = dt.timedelta(minutes=5)
OLDEST = dt.timedelta(days=30)
HOURLY_LIMIT = 20
COLUMNS = {
    "id": "incidentId",
    "society_id": "societyId",
    "number": "number",
    "kind": "kind",
    "title": "title",
    "description": "description",
    "place": "place",
    "gate_id": "gateId",
    "occurred_at": "occurredAt",
    "status": "status",
    "reported_by__name": "reportedBy",
    "resolution": "resolution",
    "resolved_by__name": "resolvedBy",
    "resolved_at": "resolvedAt",
}


def _rows(ids: list, values: str = "") -> list:
    found = {row["id"]: row for row in Incident.objects.filter(pk__in=ids).values(*COLUMNS)}
    result = map_rows([found[pk] for pk in ids], COLUMNS, values)
    if not values:
        photos: dict = {}
        for photo in IncidentPhoto.objects.filter(incident_id__in=ids, hidden_at__isnull=True).order_by("pk"):
            photos.setdefault(photo.incident_id, []).append(_photo(photo))
        for pk, data in zip(ids, result):
            data["photos"] = photos.get(pk, [])
    return result


def _photo(photo: IncidentPhoto) -> dict:
    return {"photoId": photo.pk, "name": photo.name, "contentType": photo.content_type, "size": photo.size}


def _occurred(value, society, reported: dt.datetime) -> dt.datetime | None:
    """When it happened: at most 30 days before it was reported. A slightly fast phone clock is allowed."""
    value = local_time(value, society)
    if value is None:
        return None
    now = timezone.now()
    if value > now + FAST_CLOCK:
        raise ValidationError({"occurred_at": "This cannot be in the future"})
    if value < reported - OLDEST:
        raise ValidationError({"occurred_at": "This is more than 30 days before the report"})
    return min(value, now)


class IncidentView:
    data_get = "Data fetched successfully"
    data_create = "Incident recorded"
    data_update = "Incident updated successfully"
    data_resolve = "Incident resolved"
    data_photo = "Photo attached"
    data_link = "Link created"
    data_repeat = "Incident already recorded"
    data_hide = "Photo hidden"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            Incident.objects.for_scope(scope).order_by("-occurred_at", "-pk"), params,
            search_fields=("title", "description", "place"), date_field="occurred_at",
        )
        ids, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": _rows(ids, params.values), **meta})

    def get_extract(self, scope: TenantScope, incident_id: int) -> Response:
        self._find(scope, incident_id)
        return success_response(self.data_get, _rows([incident_id])[0])

    def create_extract(self, params: CreateIncidentRequest, key: str, scope: TenantScope, actor) -> Response:
        if len(key) > 80:
            raise ValidationError({"Idempotency-Key": "At most 80 characters"})
        values = vars(params).copy()
        sent = [str(values[name]) for name in sorted(values)]
        digest = hashlib.sha256(json.dumps(sent).encode()).hexdigest()
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            if key:
                earlier = Incident.objects.filter(society=society, reported_by=actor, idempotency_key=key).first()
                if earlier:
                    if earlier.request_hash != digest:
                        raise Conflict(Constants.incident_key_reused)
                    return success_response(self.data_repeat, _rows([earlier.pk])[0])
            if society.pk not in managed(scope):
                recent = Incident.objects.filter(
                    society=society, reported_by=actor, created_at__gte=timezone.now() - dt.timedelta(hours=1)
                )
                if recent.count() >= HOURLY_LIMIT:
                    raise Throttled(detail=Constants.incident_limit)
            if params.gate_id:
                find_gate(society.pk, params.gate_id)
            values.pop("society_id")
            values["occurred_at"] = _occurred(params.occurred_at, society, timezone.now()) or timezone.now()
            values.update(idempotency_key=key, request_hash=digest if key else "")
            number = (Incident.objects.filter(society=society).aggregate(last=Max("number"))["last"] or 0) + 1
            incident = Incident.objects.create(society=society, number=number, reported_by=actor, **values)
            audit("incident_reported", incident, actor, {"number": number, "kind": incident.kind})
            publish_guard("incident_reported", society.pk, {"incidentId": incident.pk})
        return success_response(self.data_create, _rows([incident.pk])[0], status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, incident_id: int) -> Response:
        with transaction.atomic():
            incident = self._open(scope, incident_id)
            if changes.get("gate_id"):
                find_gate(incident.society_id, changes["gate_id"])
            if "occurred_at" in changes:
                changes["occurred_at"] = _occurred(changes["occurred_at"], incident.society, incident.created_at)
            apply_changes(
                incident, changes, actor, "incident_updated",
                organization_id=incident.organization_id, society_id=incident.society_id,
            )
        return success_response(self.data_update, _rows([incident_id])[0])

    def resolve_extract(self, params: ResolveRequest, scope: TenantScope, actor, incident_id: int) -> Response:
        with transaction.atomic():
            incident = self._open(scope, incident_id)
            incident.status, incident.resolution = Incident.Status.RESOLVED, params.resolution
            incident.resolved_by, incident.resolved_at = actor, timezone.now()
            incident.save()
            audit("incident_resolved", incident, actor, {"resolution": params.resolution})
        return success_response(self.data_resolve, _rows([incident_id])[0])

    def add_photo_extract(self, upload, scope: TenantScope, actor, incident_id: int) -> Response:
        kind, suffix, name = check_upload(upload, IMAGES)
        with transaction.atomic():
            incident = self._open(scope, incident_id)
            if incident.photos.filter(hidden_at__isnull=True).count() >= MAX_PHOTOS:
                raise Conflict(Constants.photo_limit)
            upload.name = stored_name(suffix)
            photo = IncidentPhoto.objects.create(
                society=incident.society, incident=incident, file=upload, name=name, content_type=kind,
                size=upload.size, uploaded_by=actor,
            )
            audit("incident_photo_added", photo, actor, {"incident_id": incident.pk, "name": name})
        return success_response(self.data_photo, _photo(photo), status.HTTP_201_CREATED)

    def photo_link_extract(self, scope: TenantScope, user, incident_id: int, photo_id: int) -> Response:
        photo = IncidentPhoto.objects.for_scope(scope).filter(
            pk=photo_id, incident_id=incident_id, hidden_at__isnull=True
        ).first()
        if photo is None:
            raise Http404
        return success_response(self.data_link, signed_link("incident", photo.pk, user))

    def hide_photo_extract(
        self, params: HidePhotoRequest, scope: TenantScope, actor, incident_id: int, photo_id: int
    ) -> Response:
        """Also on a resolved incident: an offensive picture does not wait."""
        with transaction.atomic():
            lock_society(scope, self._find(scope, incident_id).society_id)
            photo = IncidentPhoto.objects.for_scope(scope).filter(pk=photo_id, incident_id=incident_id).first()
            if photo is None:
                raise Http404
            if photo.hidden_at:
                raise Conflict(Constants.photo_hidden)
            photo.hidden_at, photo.hidden_by, photo.hidden_reason = timezone.now(), actor, params.reason
            photo.save(update_fields=["hidden_at", "hidden_by", "hidden_reason", "updated_at"])
            audit("incident_photo_hidden", photo, actor, {"incident_id": incident_id, "reason": params.reason})
        return success_response(self.data_hide, _rows([incident_id])[0])

    @staticmethod
    def _find(scope: TenantScope, incident_id: int) -> Incident:
        incident = Incident.objects.for_scope(scope).filter(pk=incident_id).first()
        if incident is None:
            raise Http404
        return incident

    def _open(self, scope: TenantScope, incident_id: int) -> Incident:
        """Locks the society, then reads the incident as it now is."""
        lock_society(scope, self._find(scope, incident_id).society_id)
        incident = self._find(scope, incident_id)
        if incident.status == Incident.Status.RESOLVED:
            raise Conflict(Constants.incident_resolved)
        return incident
