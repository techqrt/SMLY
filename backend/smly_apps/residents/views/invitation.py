"""Invitations. Creating one never looks up an account, so it cannot reveal whether one exists."""
from datetime import timedelta

from django.db import transaction
from django.db.models import Case, CharField, F, Q, QuerySet, Sum, Value, When
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.access.permission_registry import Perm
from smly_apps.accounts.notices import require_allowance
from smly_apps.accounts.sender import deliver
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.models import Society
from smly_apps.residents.access import allows
from smly_apps.residents.dataclasses.request import CreateInvitationRequest
from smly_apps.residents.models import Invitation, Occupancy, Resident
from smly_apps.organizations.dates import today
from smly_apps.residents.occupancy import occupy
from smly_apps.residents.views.family import FamilyView
from smly_apps.residents.views.resident import find_flat, find_resident
from smly_apps.staff.employment import hire
from smly_apps.staff.models import Staff
from smly_apps.units.views.common import lock_society

VALID_FOR = timedelta(days=7)
RESEND_AFTER = timedelta(seconds=60)
MAX_SENDS = 5
MAX_MESSAGES_PER_IDENTIFIER_PER_DAY = 5
MAX_PENDING_PER_SPONSOR = 10

INVITATION_COLUMNS = {
    "id": "invitationId",
    "kind": "kind",
    "name": "name",
    "identifier": "identifier",
    "society_id": "societyId",
    "society__name": "societyName",
    "flat_id": "flatId",
    "flat__number": "flatNumber",
    "flat__building__name": "buildingName",
    "relation": "relation",
    "staff_type": "staffType",
    "state": "status",
    "expires_at": "expiresAt",
    "created_at": "createdAt",
}


def with_state(queryset: QuerySet) -> QuerySet:
    """A pending invitation past its date reads as expired."""
    return queryset.annotate(
        state=Case(
            When(status=Invitation.Status.PENDING, expires_at__lte=timezone.now(), then=Value("expired")),
            default=F("status"),
            output_field=CharField(),
        )
    )


def invitation_data(invitation: Invitation) -> dict:
    rows = with_state(Invitation.objects.filter(pk=invitation.pk)).values(*INVITATION_COLUMNS)
    return map_rows(list(rows), INVITATION_COLUMNS)[0]


class InvitationView:
    data_get = "Data fetched successfully"
    data_create = "Invitation sent successfully"
    data_resend = "Invitation sent again"
    data_revoke = "Invitation revoked successfully"
    data_accept = "Invitation accepted successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope, actor) -> Response:
        queryset = apply_list_params(
            with_state(self._visible(scope, actor)).order_by("-created_at", "-pk"),
            params,
            search_fields=("name", "identifier"),
        )
        rows, meta = paginate(queryset.values(*INVITATION_COLUMNS), params)
        data = map_rows(rows, INVITATION_COLUMNS, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def create_extract(self, params: CreateInvitationRequest, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            society, fields = getattr(self, f"_{params.kind}_target")(params, scope, actor)
            self._check_allowance(scope, actor, params.kind, society.pk)
            self._check_message_limit(params.identifier)
            Invitation.objects.filter(
                society=society, identifier=params.identifier,
                status=Invitation.Status.PENDING, expires_at__lte=timezone.now(),
            ).update(status=Invitation.Status.EXPIRED)
            now = timezone.now()
            invitation = Invitation.objects.create(
                society=society, identifier=params.identifier, name=params.name, kind=params.kind,
                invited_by=actor, expires_at=now + VALID_FOR, sent_at=now, **fields,
            )
            self._audit("invitation_sent", invitation, actor)
        self._send(invitation)
        return success_response(self.data_create, invitation_data(invitation), status.HTTP_201_CREATED)

    def resend_extract(self, scope: TenantScope, actor, invitation_id: int) -> Response:
        with transaction.atomic():
            invitation = self._locked(scope, actor, invitation_id)
            if invitation.status not in (Invitation.Status.PENDING, Invitation.Status.EXPIRED):
                raise Conflict(Constants.invitation_closed)
            now = timezone.now()
            if invitation.send_count >= MAX_SENDS or invitation.sent_at > now - RESEND_AFTER:
                raise Throttled(detail=Constants.invitation_wait)
            self._check_allowance(scope, actor, invitation.kind, invitation.society_id)
            self._check_message_limit(invitation.identifier)
            invitation.status = Invitation.Status.PENDING
            invitation.expires_at = now + VALID_FOR
            invitation.sent_at = now
            invitation.send_count += 1
            invitation.save()
            self._audit("invitation_resent", invitation, actor)
        self._send(invitation)
        return success_response(self.data_resend, invitation_data(invitation))

    def revoke_extract(self, scope: TenantScope, actor, invitation_id: int) -> Response:
        with transaction.atomic():
            invitation = self._locked(scope, actor, invitation_id)
            if invitation.status == Invitation.Status.ACCEPTED:
                raise Conflict(Constants.invitation_closed)
            invitation.status = Invitation.Status.REVOKED
            invitation.save(update_fields=["status", "updated_at"])
            self._audit("invitation_revoked", invitation, actor)
        return success_response(self.data_revoke)

    def mine_extract(self, user) -> Response:
        rows = with_state(self._addressed_to(user)).order_by("-created_at").values(*INVITATION_COLUMNS)
        return success_response(self.data_get, map_rows(list(rows), INVITATION_COLUMNS))

    def accept_extract(self, user, invitation_id: int) -> Response:
        with transaction.atomic():
            found = self._addressed_to(user).filter(pk=invitation_id).first()
            if found is None:
                raise Http404
            # The invitee has no scope yet, so the society is locked directly, then all is read again.
            society = Society.objects.select_for_update().get(pk=found.society_id)
            invitation = self._addressed_to(user).filter(pk=invitation_id).first()
            if invitation is None:
                raise Http404
            if not society.is_active:
                raise Conflict(Constants.invitation_closed)
            self._join(invitation, society, user)
            invitation.status = Invitation.Status.ACCEPTED
            invitation.save(update_fields=["status", "updated_at"])
            self._audit("invitation_accepted", invitation, user)
        return success_response(self.data_accept, invitation_data(invitation))

    @staticmethod
    def _addressed_to(user) -> QuerySet:
        """Open invitations for a phone or email this account has proved it holds."""
        proved = []
        if user.phone_verified_at and user.phone:
            proved.append(user.phone)
        if user.email_verified_at and user.email:
            proved.append(user.email)
        return Invitation.objects.filter(
            identifier__in=proved, status=Invitation.Status.PENDING, expires_at__gt=timezone.now()
        )

    @staticmethod
    def _join(invitation: Invitation, society: Society, user) -> None:
        if invitation.kind == Invitation.Kind.STAFF:
            phone = "" if "@" in invitation.identifier else invitation.identifier
            hire(
                society, user,
                user=user, name=invitation.name, phone=phone,
                staff_type=invitation.staff_type, joined_on=today(society),
            )
            return
        sponsor = invitation.sponsor
        if invitation.kind == Invitation.Kind.FAMILY and (
            sponsor.end_date is not None
            or (sponsor.relation == Occupancy.Relation.OWNER and not sponsor.lives_here)
        ):
            raise Conflict(Constants.invitation_closed)
        resident, _ = Resident.objects.get_or_create(user=user, society=society)
        occupy(
            resident, invitation.flat, user,
            relation=invitation.relation or Occupancy.Relation.FAMILY,
            lives_here=invitation.lives_here,
            sponsor=sponsor,
            start_date=today(society),
            can_approve_visitors=invitation.can_approve_visitors,
            can_pay_bills=invitation.can_pay_bills,
            entered_name=invitation.name,
            entered_contact=invitation.identifier,
        )

    @staticmethod
    def _resident_target(params, scope: TenantScope, actor) -> tuple:
        flat = find_flat(scope, params.flat_id)
        if not allows(scope, Perm.resident_manage, flat.society_id):
            raise Http404
        society = lock_society(scope, flat.society_id)
        InvitationView._require_active_flat(flat)
        return society, {"flat": flat, "relation": params.relation, "lives_here": params.lives_here}

    @staticmethod
    def _family_target(params, scope: TenantScope, actor) -> tuple:
        flat = find_flat(scope, params.flat_id)
        manages = allows(scope, Perm.resident_manage, flat.society_id)
        if params.resident_id:
            resident = find_resident(scope, params.resident_id)
        else:
            resident = Resident.objects.for_scope(scope).filter(user=actor, society_id=flat.society_id).first()
        if resident is None and manages:
            raise ValidationError({"resident_id": "Say whose family this is"})
        if resident is None or resident.society_id != flat.society_id or not (
            manages or resident.user_id == actor.pk
        ):
            raise Http404
        if not manages and not resident.occupancies.filter(flat=flat, end_date__isnull=True).exists():
            raise Http404
        society = lock_society(scope, flat.society_id)
        InvitationView._require_active_flat(flat)
        sponsor = FamilyView._sponsor(resident, flat.pk)
        pending = Invitation.objects.filter(
            sponsor=sponsor, status=Invitation.Status.PENDING, expires_at__gt=timezone.now()
        )
        if pending.count() >= MAX_PENDING_PER_SPONSOR:
            raise Throttled(detail=Constants.invitation_wait)
        return society, {
            "flat": flat,
            "sponsor": sponsor,
            "can_approve_visitors": params.can_approve_visitors,
            "can_pay_bills": params.can_pay_bills,
        }

    @staticmethod
    def _staff_target(params, scope: TenantScope, actor) -> tuple:
        if not allows(scope, Perm.staff_manage, params.society_id):
            raise Http404
        return lock_society(scope, params.society_id), {"staff_type": params.staff_type}

    @staticmethod
    def _require_active_flat(flat) -> None:
        if not flat.is_active:
            raise Conflict(Constants.flat_inactive)

    @staticmethod
    def _visible(scope: TenantScope, actor) -> QuerySet:
        """Staff see the kinds they manage; a resident sees their own family's."""
        residents = scope.restrict_to_permissions((Perm.resident_manage,)).society_ids
        staff = scope.restrict_to_permissions((Perm.staff_manage,)).society_ids
        return Invitation.objects.for_scope(scope).filter(
            Q(society_id__in=residents, kind__in=[Invitation.Kind.RESIDENT, Invitation.Kind.FAMILY])
            | Q(society_id__in=staff, kind=Invitation.Kind.STAFF)
            | Q(sponsor__resident__user=actor, sponsor__end_date__isnull=True)
        )

    def _locked(self, scope: TenantScope, actor, invitation_id: int) -> Invitation:
        found = self._visible(scope, actor).filter(pk=invitation_id).first()
        if found is None:
            raise Http404
        lock_society(scope, found.society_id)
        return Invitation.objects.get(pk=found.pk)

    @staticmethod
    def _check_allowance(scope: TenantScope, actor, kind: str, society_id: int) -> None:
        """A resident inviting family could otherwise text any number of strangers."""
        if kind == Invitation.Kind.FAMILY and not allows(scope, Perm.resident_manage, society_id):
            require_allowance(actor)

    @staticmethod
    def _check_message_limit(identifier: str) -> None:
        """Revoking and inviting again must not get around the resend limit."""
        sent = Invitation.objects.filter(
            identifier=identifier, sent_at__gt=timezone.now() - timedelta(days=1)
        ).aggregate(total=Sum("send_count"))["total"]
        if (sent or 0) >= MAX_MESSAGES_PER_IDENTIFIER_PER_DAY:
            raise Throttled(detail=Constants.invitation_wait)

    @staticmethod
    def _send(invitation: Invitation) -> None:
        what = "email" if "@" in invitation.identifier else "phone number"
        deliver(
            invitation.identifier,
            f"You have been invited to {invitation.society.name} on SMLY. "
            f"Sign in or register with this {what} to accept.",
        )

    @staticmethod
    def _audit(action: str, invitation: Invitation, actor) -> None:
        record_audit(
            action=action,
            entity=invitation,
            actor=actor,
            organization_id=invitation.organization_id,
            society_id=invitation.society_id,
            new_values={"kind": invitation.kind, "flat_id": invitation.flat_id},
        )
