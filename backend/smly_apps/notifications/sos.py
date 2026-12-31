"""A resident's call for help: to the guards, the admins and the rest of the household."""
import datetime as dt

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import Throttled

from smly.constants import Roles
from smly_apps.access.holders import holders_of
from smly_apps.access.models import Membership
from smly_apps.access.permission_registry import Perm
from smly_apps.audit.models import AuditLog
from smly_apps.audit.writer import record_audit
from smly_apps.common.names import known_as
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.notifications.events import GUARD, publish, society_group
from smly_apps.residents.access import current_occupancies
from smly_apps.residents.models import Occupancy
from smly_apps.units.models import Flat

WAIT = dt.timedelta(minutes=1)


class SosView:
    data_sent = "Help has been called"
    data_no_guard = "No guard could be alerted. Call the emergency numbers now"

    def raise_extract(self, params: dict, scope: TenantScope, actor):
        home = current_occupancies(actor, scope.society_ids).filter(lives_here=True, flat_id=params["flat_id"])
        if not home.exists():
            raise Http404
        with transaction.atomic():
            # The flat lock makes two presses at once count as one. The limit is read from the
            # database, not the cache, so a cache outage never blocks a call for help.
            flat = Flat.objects.select_for_update(of=("self",), no_key=True).select_related(
                "wing", "building"
            ).get(pk=params["flat_id"])
            recent = AuditLog.objects.filter(
                society_id=flat.society_id, action="sos_raised", entity_type=flat._meta.label_lower,
                entity_id=str(flat.pk), created_at__gt=timezone.now() - WAIT,
            )
            if recent.exists():
                raise Throttled(detail="Help was already called for this flat. Try again in a minute.")
            record_audit(
                action="sos_raised", entity=flat, actor=actor,
                organization_id=flat.organization_id, society_id=flat.society_id,
            )
            household = Occupancy.objects.filter(
                flat=flat, end_date__isnull=True, lives_here=True, resident__is_active=True,
                resident__user__isnull=False,
            ).values_list("resident__user_id", flat=True)
            told = set(holders_of(flat.society_id, Perm.notification_emergency)) | set(household)
            told.discard(actor.pk)
            place = f"{flat.wing.name if flat.wing else flat.building.name}-{flat.number}"
            who = known_as(flat.society_id, [actor.pk])[actor.pk][0]
            body = f"{who or 'A resident'} in flat {place} needs help."
            if params["note"]:
                body = f"{body} {params['note']}"
            publish(
                "emergency_sos", {"societyId": flat.society_id, "flatId": flat.pk},
                [society_group(flat.society_id, GUARD)], users=sorted(told), title=f"SOS: flat {place}",
                body=body[:300], required=True, strict=True,
            )
        guards = (
            Membership.objects.filter(
                society_id=flat.society_id, role__code=Roles.guard, is_active=True, user__is_active=True
            ).exclude(user_id=actor.pk).values("user_id").distinct().count()
        )
        return success_response(
            self.data_sent if guards else self.data_no_guard,
            {"flatId": flat.pk, "told": len(told), "guardsTold": guards}, status.HTTP_201_CREATED,
        )
