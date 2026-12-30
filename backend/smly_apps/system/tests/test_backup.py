import base64
import io
import shutil
import tempfile
from pathlib import Path
from unittest import mock

import pgserver
import psycopg
from django.core.management import CommandError, call_command
from django.db import connections
from django.test import SimpleTestCase, TransactionTestCase, override_settings

from smly.constants import Roles
from smly_apps.notifications.models import Notification
from smly_apps.organizations.tests.base import OrganizationTestCase
from smly_apps.system.backup import crypto
from smly_apps.system.backup.run import ToolFailed, back_up
from smly_apps.system.models import BackupRun
from smly_apps.system.tasks import daily_backup
from smly_apps.testsupport.factories import make_member, make_society, make_user

URL = "/api/v1/system/backup-status/"
PG_BIN = str(Path(pgserver.__file__).parent / "pginstall" / "bin")
KEY = base64.urlsafe_b64encode(b"k" * 32).decode()
OTHER = base64.urlsafe_b64encode(b"o" * 32).decode()


def sealed(plain: bytes, key: str = KEY) -> bytes:
    out = io.BytesIO()
    writer = crypto.EncryptingWriter(out, crypto.read_key(key))
    writer.write(plain)
    writer.finish()
    return out.getvalue()


def opened(data: bytes, *keys: str) -> bytes:
    return b"".join(crypto.decrypted(io.BytesIO(data), [crypto.read_key(k) for k in keys or (KEY,)]))


class CryptoTests(SimpleTestCase):
    @mock.patch.object(crypto, "CHUNK", 10)
    def test_only_an_untouched_file_opens(self):
        plain = bytes(range(35))
        good = sealed(plain)
        self.assertEqual(opened(good), plain)
        self.assertEqual(opened(good, OTHER, KEY), plain)
        self.assertNotIn(plain[:10], good)
        last = 4 + 5 + 16
        flipped = bytearray(good)
        flipped[60] ^= 1
        for bad in (good[:-last], good[:-3], good + b"x", bytes(flipped), b"not a backup"):
            with self.assertRaises(crypto.BrokenBackup):
                opened(bad)
        with self.assertRaises(crypto.BrokenBackup):
            opened(good, OTHER)

    def test_a_short_key_is_refused(self):
        with self.assertRaises(crypto.BackupKeyError):
            crypto.read_key("abc")


class Folders:
    def setUp(self):
        super().setUp()
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        self.backups, self.media = root / "backups", root / "media"
        self.media.mkdir()
        (self.media / "photo.txt").write_text("a resident's upload")
        self.restored = root / "restored"
        override = override_settings(
            BACKUP_DIR=str(self.backups), BACKUP_KEYS=[KEY], BACKUP_KEEP=2, PRIVATE_MEDIA_ROOT=str(self.media),
            PG_BIN_DIR=PG_BIN,
        )
        override.enable()
        self.addCleanup(override.disable)


class RestoreDrillTests(Folders, TransactionTestCase):
    """A real backup and a real restore, on the server the tests run on."""

    databases = {"default", "archive"}
    # Puts back what the migrations seeded, for the tests that follow.
    serialized_rollback = True

    def database(self, name: str) -> str:
        with connections["default"].cursor() as cursor:
            cursor.execute(f"DROP DATABASE IF EXISTS {name}")
            cursor.execute(f"CREATE DATABASE {name}")
        self.addCleanup(self.drop, name)
        return name

    @staticmethod
    def drop(name: str) -> None:
        with connections["default"].cursor() as cursor:
            cursor.execute(f"DROP DATABASE IF EXISTS {name}")

    def counts(self, name: str) -> dict:
        settings = connections["default"].settings_dict
        reach = {"host": settings["HOST"], "port": settings["PORT"], "user": settings["USER"]}
        with psycopg.connect(dbname=name, **{k: v for k, v in reach.items() if v}) as link:
            tables = [row[0] for row in link.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
            return {t: link.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}

    def test_a_backup_restores_with_the_same_rows(self):
        society = make_society("RWP", "DRILL")
        make_member(make_user("9100000077"), Roles.society_admin, society)
        run = back_up()
        self.assertEqual((run.status, len(run.files)), ("completed", 3))
        default, archive, files = (self.backups / name for name in run.files)
        self.assertEqual(oct(default.stat().st_mode & 0o777), "0o600")
        self.assertNotIn(b"9100000077", default.read_bytes())

        for dump, alias in ((default, "default"), (archive, "archive")):
            target = self.database(f"smly_drill_{alias}")
            call_command("restore_backup", str(dump), into=target, verbosity=0, stdout=io.StringIO())
            live = self.counts(connections[alias].settings_dict["NAME"])
            copy = self.counts(target)
            # The run's own row changes after the dump is taken.
            live.pop("backup_runs", None), copy.pop("backup_runs", None)
            self.assertEqual(copy, live)
            self.assertTrue(copy)

        # Never over something that is there.
        with self.assertRaisesMessage(CommandError, "already has tables"):
            call_command("restore_backup", str(default), into="smly_drill_default", stdout=io.StringIO())
        call_command("restore_backup", str(files), into=str(self.restored), stdout=io.StringIO())
        self.assertEqual((self.restored / "photo.txt").read_text(), "a resident's upload")
        with self.assertRaisesMessage(CommandError, "not empty"):
            call_command("restore_backup", str(files), into=str(self.restored), stdout=io.StringIO())


class RunTests(Folders, OrganizationTestCase):
    def fake_dump(self):
        return mock.patch("smly_apps.system.backup.run._dump", lambda alias, writer: writer.write(b"dump"))

    def test_old_copies_go_only_after_a_new_one(self):
        with self.fake_dump():
            first, second, third = back_up(), back_up(), back_up()
        first.refresh_from_db()
        self.assertIsNotNone(first.removed_at)
        on_disk = sorted(path.name for path in self.backups.iterdir())
        self.assertEqual(on_disk, sorted([*second.files, *third.files]))

    def test_a_failure_keeps_old_copies_and_tells_rwp(self):
        with self.fake_dump():
            good = back_up()
        with self.settings(PG_BIN_DIR="/nowhere"), self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(FileNotFoundError):
                back_up()
        failed = BackupRun.objects.latest("pk")
        self.assertEqual((failed.status, failed.error_type), ("failed", "FileNotFoundError"))
        self.assertEqual(sorted(p.name for p in self.backups.iterdir()), sorted(good.files))
        told = Notification.objects.filter(event="backup_failed")
        self.assertEqual([row.user for row in told], [self.rwp])

    def test_a_failing_tool_leaves_nothing(self):
        refused = ToolFailed("pg_dump", 1, "detail")
        with mock.patch("smly_apps.system.backup.run._dump", side_effect=refused):
            with self.assertRaises(ToolFailed):
                back_up()
        self.assertEqual(list(self.backups.iterdir()), [])

    def test_status_is_for_rwp(self):
        for user in (self.admin, self.owner, self.guard, self.nobody):
            self.data(self.call(user, "get", URL), 403)
        data = self.data(self.call(self.rwp, "get", URL))
        self.assertEqual((data["configured"], data["overdue"], data["lastSuccess"]), (True, True, None))
        with self.fake_dump():
            daily_backup()
        data = self.data(self.call(self.rwp, "get", URL))
        self.assertEqual((data["overdue"], data["copiesKept"], data["keepLimit"]), (False, 1, 2))
        self.assertNotIn("files", data["lastSuccess"])

    def test_off_until_configured(self):
        with self.settings(BACKUP_DIR=""):
            self.assertEqual(daily_backup(), "not configured")
            self.assertFalse(self.data(self.call(self.rwp, "get", URL))["configured"])
        self.assertFalse(BackupRun.objects.exists())
