from django.db import models


class BackupRun(models.Model):
    """One attempt at a backup. Not society data: the whole system is backed up together."""

    class Status(models.TextChoices):
        RUNNING = "running"
        COMPLETED = "completed"
        FAILED = "failed"

    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    size = models.PositiveBigIntegerField(default=0)
    files = models.JSONField(default=list, blank=True)
    error_type = models.CharField(max_length=100, blank=True, default="")
    removed_at = models.DateTimeField(null=True, blank=True)
    """When the files were deleted as too old."""

    class Meta:
        db_table = "backup_runs"
        indexes = [models.Index(fields=["status", "started_at"], name="backup_runs_status_time")]
