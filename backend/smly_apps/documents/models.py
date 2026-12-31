from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

from smly_apps.common.tenancy import SocietyScopedModel


class DocumentCategory(SocietyScopedModel):
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "document_categories"
        constraints = [models.UniqueConstraint("society", Lower("name"), name="document_categories_name")]


def document_path(row: "Document", filename: str) -> str:
    return f"documents/{row.society_id}/{filename}"


class Document(SocietyScopedModel):
    """A society record. Its file is never swapped: a newer one is a new document."""

    category = models.ForeignKey(DocumentCategory, on_delete=models.PROTECT, related_name="+")
    title = models.CharField(max_length=150)
    description = models.TextField(max_length=2000, blank=True, default="")
    wing_ids = models.JSONField(default=list, blank=True)
    """Empty means the whole society."""
    admins_only = models.BooleanField(default=False)
    file = models.FileField(upload_to=document_path, max_length=200)
    file_name = models.CharField(max_length=150)
    content_type = models.CharField(max_length=50)
    size = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    request_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "documents"
        constraints = [
            models.UniqueConstraint(
                fields=["society", "uploaded_by", "idempotency_key"],
                condition=~models.Q(idempotency_key=""), name="documents_key",
            )
        ]
        indexes = [models.Index(fields=["society", "-created_at"], name="documents_list")]
