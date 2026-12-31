from django.db import transaction
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import ValidationError

from smly_apps.common.mapper import map_rows
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.notifications.models import NotificationTemplate
from smly_apps.notifications.templates import missing_for
from smly_apps.organizations.views.common import apply_changes
from smly_apps.units.views.common import lock_society

COLUMNS = {
    "id": "templateId",
    "society_id": "societyId",
    "event": "event",
    "channel": "channel",
    "subject": "subject",
    "body": "body",
    "provider_template_id": "providerTemplateId",
    "is_active": "isActive",
}


class TemplateView:
    data_get = "Data fetched successfully"
    data_create = "Template saved"
    data_update = "Template updated successfully"

    def get_all_extract(self, scope: TenantScope, society_id: int):
        if society_id not in scope.society_ids:
            raise Http404
        rows = NotificationTemplate.objects.filter(society_id=society_id).order_by("event", "channel")
        return success_response(self.data_get, map_rows(rows.values(*COLUMNS), COLUMNS))

    def create_extract(self, params: dict, scope: TenantScope, actor):
        values = dict(params)
        with transaction.atomic():
            society = lock_society(scope, values.pop("society_id"))
            same = NotificationTemplate.objects.filter(
                society=society, event=values["event"], channel=values["channel"]
            )
            if same.exists():
                raise ValidationError({"event": "This event already has a template on this channel"})
            row = NotificationTemplate(society=society)
            for name, value in values.items():
                setattr(row, name, value)
            self._check(row)
            row.save()
        return self._answer(self.data_create, row.pk, status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, template_id: int):
        with transaction.atomic():
            row = NotificationTemplate.objects.filter(pk=template_id, society_id__in=scope.society_ids).first()
            if row is None:
                raise Http404
            lock_society(scope, row.society_id)
            body = changes.get("body", row.body)
            template_id_ = changes.get("provider_template_id", row.provider_template_id)
            # Switching off a template made before these checks must still work.
            if set(changes) - {"is_active"}:
                self._check(NotificationTemplate(
                    event=row.event, channel=row.channel, body=body, provider_template_id=template_id_,
                    subject=changes.get("subject", row.subject),
                ))
            apply_changes(
                row, changes, actor, "notification_template_updated",
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return self._answer(self.data_update, row.pk)

    @staticmethod
    def _check(row: NotificationTemplate) -> None:
        missing = missing_for(row.event, f"{row.subject} {row.body}")
        if missing:
            names = ", ".join(f"{{{name}}}" for name in missing)
            raise ValidationError({"body": f"This message has no {names}"})
        if row.channel != "email" and not row.provider_template_id:
            raise ValidationError({"provider_template_id": "The provider's id for the approved text"})

    @staticmethod
    def _answer(message: str, pk: int, code: int = status.HTTP_200_OK):
        found = NotificationTemplate.objects.filter(pk=pk).values(*COLUMNS)
        return success_response(message, map_rows(found, COLUMNS)[0], code)
