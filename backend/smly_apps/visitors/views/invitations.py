"""Advance invitations. The code is shown once; a keyed hash is what stays."""
import datetime as dt
import secrets

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.http import Http404
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.dates import local_time
from smly_apps.organizations.models import Society
from smly_apps.residents.models import Occupancy
from smly_apps.visitors.access import APPROVERS, approver_occupancies, approvers_of, resident_visits
from smly_apps.visitors.dataclasses.request import CreateInvitationRequest, VerifyCodeRequest
from smly_apps.visitors.models import VisitInvitation
from smly_apps.visitors.views.common import audit

MAX_SPAN = dt.timedelta(days=365)
COLUMNS = {
    "id": "invitationId",
    "society_id": "societyId",
    "flat_id": "flatId",
    "flat__number": "flatNumber",
    "name": "name",
    "phone": "phone",
    "valid_from": "validFrom",
    "valid_until": "validUntil",
    "single_use": "singleUse",
    "revoked_at": "revokedAt",
    "used_at": "usedAt",
    "created_at": "createdAt",
}


def code_hash(society_id: int, code: str) -> str:
    return salted_hmac("visit-code", f"{society_id}:{code}", algorithm="sha256").hexdigest()


def usable(society_id: int, code: str, lock: bool = False) -> VisitInvitation:
    """One answer for every kind of failure, so a guess learns nothing."""
    queryset = VisitInvitation.objects.filter(society_id=society_id, code_hash=code_hash(society_id, code))
    if lock:
        queryset = queryset.select_for_update(of=("self",), no_key=True)
    row = queryset.select_related("flat", "flat__building", "created_by").first()
    now = timezone.now()
    valid = (
        row is not None
        and row.revoked_at is None
        and row.valid_from <= now <= row.valid_until
        and not (row.single_use and row.used_at)
        # An invitation ends when the person who made it can no longer answer for the flat.
        and row.created_by_id in approvers_of(row.flat_id)
    )
    if not valid:
        raise ValidationError({"code": Constants.code_invalid})
    return row


def redeem(society: Society, flat_id: int, code: str) -> VisitInvitation:
    """Call inside a transaction."""
    row = usable(society.pk, code, lock=True)
    if row.flat_id != flat_id:
        raise ValidationError({"code": Constants.code_invalid})
    row.used_at = timezone.now()
    row.save(update_fields=["used_at", "updated_at"])
    return row


def require_pass(visit) -> None:
    """A visit that came with a pass needs the pass to stand at entry too."""
    if not visit.invitation_id:
        return
    row = VisitInvitation.objects.get(pk=visit.invitation_id)
    if row.revoked_at or row.created_by_id not in approvers_of(row.flat_id):
        raise Conflict(Constants.code_invalid)


def release_code(visit) -> None:
    """A visit cancelled before entry gives a one-time code back."""
    if visit.invitation_id:
        VisitInvitation.objects.filter(pk=visit.invitation_id, single_use=True).update(
            used_at=None, updated_at=timezone.now()
        )


def _own(scope: TenantScope, user):
    """What was made since the person moved in, and every older pass that still admits someone."""
    mine = approver_occupancies(user, scope.society_ids)
    creator = Occupancy.objects.filter(
        APPROVERS, flat_id=OuterRef("flat_id"), resident__user_id=OuterRef("created_by_id"),
        end_date__isnull=True, resident__is_active=True, resident__user__is_active=True,
    )
    live = VisitInvitation.objects.filter(
        Exists(creator), flat_id__in=mine.values("flat_id"), revoked_at__isnull=True,
        valid_until__gt=timezone.now(),
    ).exclude(single_use=True, used_at__isnull=False)
    return VisitInvitation.objects.filter(resident_visits(mine) | Q(pk__in=live.values("pk")))


def _rows(queryset, values: str = "") -> list:
    return map_rows(list(queryset.values(*COLUMNS)), COLUMNS, values)


class InvitationView:
    data_get = "Data fetched successfully"
    data_create = "Invitation created. The code is shown only now."
    data_revoke = "Invitation revoked"
    data_verify = "The code is valid"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user) -> Response:
        queryset = apply_list_params(
            _own(scope, user).order_by("-created_at", "-pk"), params, search_fields=("name", "phone")
        )
        rows, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(rows, COLUMNS, params.values), **meta})

    def get_extract(self, scope: TenantScope, user, invitation_id: int) -> Response:
        rows = _rows(_own(scope, user).filter(pk=invitation_id))
        if not rows:
            raise Http404
        return success_response(self.data_get, rows[0])

    def create_extract(self, params: CreateInvitationRequest, scope: TenantScope, actor) -> Response:
        occupancy = approver_occupancies(actor, scope.society_ids).filter(flat_id=params.flat_id).first()
        if occupancy is None:
            raise Http404
        now = timezone.now()
        society = Society.objects.select_related("organization").get(pk=occupancy.society_id)
        start = local_time(params.valid_from, society) or now
        until = local_time(params.valid_until, society)
        if until <= max(start, now):
            raise ValidationError({"valid_until": "This has to be after the start, and in the future"})
        if until - start > MAX_SPAN:
            raise ValidationError({"valid_until": "At most a year"})
        with transaction.atomic():
            # The lock keeps two invitations from drawing the same code.
            society = Society.objects.select_for_update(no_key=True).get(pk=occupancy.society_id)
            code = f"{secrets.randbelow(10**8):08d}"
            while VisitInvitation.objects.filter(society=society, code_hash=code_hash(society.pk, code)).exists():
                code = f"{secrets.randbelow(10**8):08d}"
            row = VisitInvitation.objects.create(
                society=society, flat_id=params.flat_id, created_by=actor, name=params.name, phone=params.phone,
                valid_from=start, valid_until=until, single_use=params.single_use,
                code_hash=code_hash(society.pk, code),
            )
            audit("visit_invitation_created", row, actor, {"flat_id": row.flat_id, "single_use": row.single_use})
        data = _rows(VisitInvitation.objects.filter(pk=row.pk))[0]
        return success_response(self.data_create, {**data, "code": code}, status.HTTP_201_CREATED)

    def revoke_extract(self, scope: TenantScope, actor, invitation_id: int) -> Response:
        with transaction.atomic():
            row = _own(scope, actor).select_for_update(of=("self",), no_key=True).filter(pk=invitation_id).first()
            if row is None:
                raise Http404
            if row.revoked_at is None:
                row.revoked_at = timezone.now()
                row.save(update_fields=["revoked_at", "updated_at"])
                audit("visit_invitation_revoked", row, actor, {"flat_id": row.flat_id})
        return success_response(self.data_revoke, _rows(VisitInvitation.objects.filter(pk=row.pk))[0])

    def verify_extract(self, params: VerifyCodeRequest, scope: TenantScope) -> Response:
        if params.society_id not in scope.society_ids:
            raise Http404
        row = usable(params.society_id, params.code)
        data = _rows(VisitInvitation.objects.filter(pk=row.pk))[0]
        data["buildingName"] = row.flat.building.name
        return success_response(self.data_verify, data)
