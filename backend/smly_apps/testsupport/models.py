from django.db import models

from smly_apps.common.tenancy import SocietyScopedModel


class Note(SocietyScopedModel):
    """Stands in for a business table in tenancy and list tests."""

    title = models.CharField(max_length=100)

    class Meta:
        db_table = "test_notes"
