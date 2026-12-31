"""Family members: managed by `resident.manage`, or by the owner or tenant they belong to."""
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.access.permission_registry import Perm
from smly_apps.accounts.notices import require_allowance, tell_added
from smly_apps.accounts.provisioning import find_or_create_user
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.views.common import apply_changes
from smly_apps.residents.access import allows
from smly_apps.residents.dataclasses.request import AddFamilyRequest
from smly_apps.residents.models import Occupancy, Resident
from smly_apps.organizations.dates import past_date
from smly_apps.residents.occupancy import end, occupy
from smly_apps.residents.views.common import occupancy_rows
from smly_apps.residents.views.resident import find_resident
from smly_apps.units.views.common import lock_society


class FamilyView:
    data_get = "Data fetched successfully"
    data_create = "Family member added successfully"
    data_update = "Family member updated successfully"
    data_delete = "Family member removed successfully"

    def get_all_extract(self, scope: TenantScope, actor, resident_id: int) -> Response:
        resident = self._resident(scope, actor, resident_id, Perm.resident_view)
        members = Occupancy.objects.filter(sponsor__resident=resident, end_date__isnull=True).order_by("pk")
        return success_response(self.data_get, occupancy_rows(members))

    def create_extract(
        self, params: AddFamilyRequest, scope: TenantScope, actor, resident_id: int
    ) -> Response:
        with transaction.atomic():
            resident = self._resident(scope, actor, resident_id, Perm.resident_manage)
            society = lock_society(scope, resident.society_id)
            by_resident = not allows(scope, Perm.resident_manage, resident.society_id)
            if by_resident:
                require_allowance(actor)
            sponsor = self._sponsor(resident, params.flat_id)
            start = past_date(society, params.start_date)
            user = find_or_create_user(params.identifier, params.name)
            if user.pk == resident.user_id:
                raise Conflict(Constants.already_in_flat)
            member, _ = Resident.objects.get_or_create(user=user, society=society)
            occupancy = occupy(
                member, sponsor.flat, actor,
                relation=Occupancy.Relation.FAMILY,
                sponsor=sponsor,
                start_date=start,
                can_approve_visitors=params.can_approve_visitors,
                can_pay_bills=params.can_pay_bills,
                entered_name=params.name,
                entered_contact=params.identifier,
            )
            if by_resident:
                record_audit(
                    action="added_notice_sent", entity=occupancy, actor=actor,
                    organization_id=society.organization_id, society_id=society.pk,
                )
        tell_added(params.identifier, society, "a family member")
        return success_response(self.data_create, self._data(occupancy), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, occupancy_id: int) -> Response:
        with transaction.atomic():
            member = self._locked_member(scope, actor, occupancy_id)
            apply_changes(
                member, changes, actor, "family_member_updated",
                organization_id=member.organization_id, society_id=member.society_id,
            )
        return success_response(self.data_update, self._data(member))

    def delete_extract(self, scope: TenantScope, actor, occupancy_id: int) -> Response:
        with transaction.atomic():
            member = self._locked_member(scope, actor, occupancy_id)
            end(member, past_date(member.society, None), actor)
        return success_response(self.data_delete)

    @staticmethod
    def _resident(scope: TenantScope, actor, resident_id: int, permission: str) -> Resident:
        resident = find_resident(scope, resident_id)
        if resident.user_id != actor.pk and not allows(scope, permission, resident.society_id):
            raise Http404
        return resident

    @staticmethod
    def _sponsor(resident: Resident, flat_id: int | None) -> Occupancy:
        """The owner or tenant occupancy the new member joins."""
        sponsors = resident.occupancies.filter(
            Q(relation=Occupancy.Relation.TENANT) | Q(relation=Occupancy.Relation.OWNER, lives_here=True),
            end_date__isnull=True,
        ).select_related("flat")
        if flat_id:
            sponsors = sponsors.filter(flat_id=flat_id)
        found = list(sponsors[:2])
        if not found:
            raise ValidationError("Family can be added only by a tenant, or an owner who lives in the flat")
        if len(found) > 1:
            raise ValidationError({"flat_id": "Say which flat"})
        return found[0]

    @staticmethod
    def _locked_member(scope: TenantScope, actor, occupancy_id: int) -> Occupancy:
        members = Occupancy.objects.for_scope(scope).filter(
            pk=occupancy_id, relation=Occupancy.Relation.FAMILY, end_date__isnull=True
        )
        found = members.first()
        if found is None:
            raise Http404
        lock_society(scope, found.society_id)
        member = members.select_related("sponsor__resident", "resident", "society__organization").first()
        if member is None:
            raise Http404
        if member.sponsor.resident.user_id != actor.pk and not allows(
            scope, Perm.resident_manage, member.society_id
        ):
            raise Http404
        return member

    @staticmethod
    def _data(occupancy: Occupancy) -> dict:
        return occupancy_rows(Occupancy.objects.filter(pk=occupancy.pk))[0]
