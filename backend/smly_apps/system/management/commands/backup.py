from django.core.management.base import BaseCommand, CommandError

from smly_apps.system.backup.run import ToolFailed, back_up


class Command(BaseCommand):
    help = "Make one encrypted backup of the databases and uploaded files now."

    def handle(self, *args, **options) -> None:
        try:
            run = back_up()
        except ToolFailed as error:
            raise CommandError(f"{error}\n{error.detail}") from None
        except Exception as error:
            raise CommandError(str(error)) from None
        self.stdout.write(f"Backup {run.pk} done: {', '.join(run.files)}")
