from django.core.management.base import BaseCommand

from smly_apps.archive.archiver import archive_old


class Command(BaseCommand):
    help = "Moves gate records older than ARCHIVE_AFTER_DAYS to the archive database."

    def handle(self, *args, **options) -> None:
        self.stdout.write(", ".join(f"{count} {kind}(s)" for kind, count in archive_old().items()) + " archived")
