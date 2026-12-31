"""Makes the backups: both databases with `pg_dump`, and the uploaded files.

Each run writes new encrypted files into `BACKUP_DIR`. Older copies go only after a newer run
has succeeded.
"""
import logging
import os
import shutil
import subprocess
import tarfile
import tempfile
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings
from django.db import connection, connections, transaction
from django.utils import timezone

from smly.constants import Roles
from smly_apps.access.models import Membership
from smly_apps.notifications.events import publish
from smly_apps.organizations.models import Society
from smly_apps.system.backup.crypto import CHUNK, EncryptingWriter, read_key
from smly_apps.system.models import BackupRun

logger = logging.getLogger(__name__)

DATABASES = ("default", "archive")
# Any fixed number: only one backup at a time holds it.
LOCK = 8_201_220


class BackupNotConfigured(Exception):
    pass


class BackupBusy(Exception):
    pass


class ToolFailed(Exception):
    """`detail` is for the person running a command; it is not logged or stored."""

    def __init__(self, tool: str, code: int, detail: str) -> None:
        super().__init__(f"{tool} failed with code {code}")
        self.detail = detail


def configured() -> bool:
    return bool(settings.BACKUP_DIR and settings.BACKUP_KEYS)


def tool(name: str) -> str:
    found = shutil.which(name, path=settings.PG_BIN_DIR or None)
    if found is None:
        raise FileNotFoundError(f"{name} was not found. Install the PostgreSQL client or set PG_BIN_DIR.")
    return found


def server_environment(alias: str) -> dict:
    """How the PostgreSQL tools reach a database. The password never goes on the command line."""
    database = connections[alias].settings_dict
    wanted = {
        "PGHOST": database["HOST"], "PGPORT": database["PORT"], "PGUSER": database["USER"],
        "PGPASSWORD": database["PASSWORD"], "PGSSLMODE": database.get("OPTIONS", {}).get("sslmode"),
    }
    return {**os.environ, **{name: str(value) for name, value in wanted.items() if value}}


def _dump(alias: str, writer: EncryptingWriter) -> None:
    name = connections[alias].settings_dict["NAME"]
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(
            [tool("pg_dump"), "--format=custom", "--no-password", "--dbname", name],
            env=server_environment(alias), stdout=subprocess.PIPE, stderr=errors,
        )
        try:
            while chunk := process.stdout.read(CHUNK):
                writer.write(chunk)
        except BaseException:
            process.kill()
            raise
        finally:
            process.stdout.close()
            code = process.wait()
        if code:
            errors.seek(0)
            raise ToolFailed("pg_dump", code, errors.read()[-2000:].decode(errors="replace"))


def _files(writer: EncryptingWriter) -> None:
    root = Path(settings.PRIVATE_MEDIA_ROOT)
    with tarfile.open(fileobj=writer, mode="w|") as archive:
        if root.is_dir():
            archive.add(root, arcname=".")


@contextmanager
def _encrypted(path: Path, key: bytes):
    partial = path.with_name(path.name + ".part")
    descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as target:
            writer = EncryptingWriter(target, key)
            yield writer
            writer.finish()
            target.flush()
            os.fsync(target.fileno())
        partial.rename(path)
    finally:
        partial.unlink(missing_ok=True)


def _folder() -> Path:
    if not configured():
        raise BackupNotConfigured("Set BACKUP_DIR and BACKUP_KEY")
    folder = Path(settings.BACKUP_DIR).resolve()
    if folder.is_relative_to(Path(settings.PRIVATE_MEDIA_ROOT).resolve()):
        raise BackupNotConfigured("BACKUP_DIR cannot be inside the uploaded files")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder


@contextmanager
def _alone():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK])
        if not cursor.fetchone()[0]:
            raise BackupBusy("A backup is already running")
        try:
            yield
        finally:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK])


def back_up() -> BackupRun:
    """One full backup. A fault is recorded, told to RWP, and raised."""
    if not configured():
        raise BackupNotConfigured("Set BACKUP_DIR and BACKUP_KEY")
    with _alone():
        # Nothing else is running, so a run still marked so was stopped half way.
        BackupRun.objects.filter(status=BackupRun.Status.RUNNING).update(
            status=BackupRun.Status.FAILED, finished_at=timezone.now(), error_type="Interrupted"
        )
        run = BackupRun.objects.create()
        written: list = []
        try:
            folder = _folder()
            _settle_interrupted(folder)
            key = read_key(settings.BACKUP_KEYS[0])
            fills = [lambda writer, a=alias: _dump(a, writer) for alias in DATABASES] + [_files]
            for name, fill in zip(_names(run), fills, strict=True):
                with _encrypted(folder / name, key) as writer:
                    fill(writer)
                written.append(name)
        except Exception as error:
            for name in written:
                (folder / name).unlink(missing_ok=True)
            _failed(run, type(error).__name__)
            raise
        run.files = written
        run.size = sum((folder / name).stat().st_size for name in written)
        run.status, run.finished_at = BackupRun.Status.COMPLETED, timezone.now()
        run.save()
        _prune(folder)
    return run


def _names(run: BackupRun) -> list:
    """The files of one run, in the order they are written."""
    stamp = f"smly-{run.started_at:%Y%m%d-%H%M%S}-{run.pk}"
    return [*(f"{stamp}-{alias}.dump.enc" for alias in DATABASES), f"{stamp}-files.tar.enc"]


def _settle_interrupted(folder: Path) -> None:
    """What a stopped run left behind. A complete set is kept: that run only missed saying so, and a
    restored database shows the very run it was taken from as unfinished. Part of a set is removed."""
    for run in BackupRun.objects.filter(error_type="Interrupted", removed_at__isnull=True):
        names = _names(run)
        if all((folder / name).is_file() for name in names):
            run.files, run.size = names, sum((folder / name).stat().st_size for name in names)
            run.status, run.error_type = BackupRun.Status.COMPLETED, ""
        else:
            for name in names:
                (folder / name).unlink(missing_ok=True)
                (folder / f"{name}.part").unlink(missing_ok=True)
            run.removed_at = timezone.now()
        run.save()


def _prune(folder: Path) -> None:
    """Only files this system recorded are ever removed."""
    kept = BackupRun.objects.filter(status=BackupRun.Status.COMPLETED, removed_at__isnull=True)
    for old in list(kept.order_by("-started_at", "-pk")[settings.BACKUP_KEEP:]):
        for name in old.files:
            (folder / Path(name).name).unlink(missing_ok=True)
        old.removed_at = timezone.now()
        old.save(update_fields=["removed_at"])


def _failed(run: BackupRun, error_type: str) -> None:
    run.status, run.finished_at, run.error_type = BackupRun.Status.FAILED, timezone.now(), error_type
    run.save()
    logger.error("Backup %s failed: %s", run.pk, error_type)
    admins = Membership.objects.filter(role__code=Roles.rwp_super_admin, is_active=True)
    for organization_id in set(admins.values_list("organization_id", flat=True)):
        # A notification belongs to a society; RWP's admins are in none, so the first one carries it.
        society = Society.objects.filter(organization_id=organization_id, is_active=True).order_by("pk").first()
        if society is None:
            continue
        users = list(admins.filter(organization_id=organization_id).values_list("user_id", flat=True))
        with transaction.atomic():
            publish(
                "backup_failed", {"societyId": society.pk}, [], users=users, title="Backup failed",
                body=f"The database backup did not finish ({error_type}).", required=True,
                dedupe=f"backup-failed-{run.pk}",
            )
