from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from smly_apps.system.backup.restore import restore_database, restore_files
from smly_apps.system.backup.run import ToolFailed


class Command(BaseCommand):
    help = "Restore one backup file into an empty database, or the uploaded files into an empty folder."

    def add_arguments(self, parser) -> None:
        parser.add_argument("file", type=Path)
        parser.add_argument("--into", required=True, help="Empty database name, or empty folder for *.tar.enc")
        parser.add_argument("--database", choices=["default", "archive"], help="Which server to restore on")

    def handle(self, *args, file: Path, into: str, database: str | None, **options) -> None:
        try:
            if file.name.endswith(".tar.enc"):
                restore_files(file, Path(into))
            else:
                alias = database or ("archive" if file.name.endswith("-archive.dump.enc") else "default")
                restore_database(file, into, alias)
        except ToolFailed as error:
            raise CommandError(f"{error}\n{error.detail}") from None
        except Exception as error:
            raise CommandError(str(error)) from None
        self.stdout.write(f"Restored {file.name} into {into}")
