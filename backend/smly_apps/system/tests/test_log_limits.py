import datetime as dt
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.utils import timezone

from smly.constants import Roles
from smly_apps.audit.models import AuditLog
from smly_apps.audit.writer import record_audit
from smly_apps.notifications.models import Notification
from smly_apps.system.backup.run import back_up
from smly_apps.system.models import BackupRun
from smly_apps.system.tests.test_backup import URL, Folders
from smly_apps.system.tests.test_logs import SUPER, LogTestCase
from smly_apps.testsupport.factories import make_member, make_user

LOGS = "audit-logs/?limit=100"


class NameAndDateTests(LogTestCase):
    def shared(self):
        """A person of two societies, unnamed in Green."""
        person = make_user("9100000050", name="Their Blue Name")
        make_member(person, Roles.owner, self.green)
        make_member(person, Roles.owner, self.blue)
        return person

    def test_a_society_never_sees_another_societys_name_for_someone(self):
        person = self.shared()
        record_audit(
            "complaint_raised", person, person,
            organization_id=self.organization.pk, society_id=self.green.pk,
        )
        record_audit("login", person, person)
        audit = self.get(self.admin, f"audit-logs/?actor_id={person.pk}")["data"]
        activity = self.get(self.admin, f"activity-logs/?person_id={person.pk}")["data"]
        for name in (audit[0]["actorName"], activity[0]["userName"]):
            self.assertNotEqual(name, "Their Blue Name")
        self.assertEqual(self.get(self.rwp, f"audit-logs/?actor_id={person.pk}")["data"][0]["actorName"], person.name)

    def test_years_outside_the_range_are_refused(self):
        for path in ("audit-logs/", "activity-logs/"):
            for query in ("to_date=9999-12-31", "from_date=0001-01-01"):
                self.get(self.admin, f"{path}?{query}", 400)
        self.get(self.rwp, "audit-logs/?to_date=9999-12-31", 400, base=SUPER)

    def test_a_rename_is_in_the_societys_log_without_a_header(self):
        person = make_user("9100000051", name="Before")
        make_member(person, Roles.owner, self.green)
        self.data(self.call(self.admin, "patch", f"/api/v1/users/{person.pk}/", {"name": "After"}))
        entry = AuditLog.objects.get(action="user_updated")
        self.assertEqual((entry.society_id, entry.new_values), (self.green.pk, {"name": "After"}))

    def test_each_society_gets_only_its_own_old_name(self):
        person = self.shared()
        self.data(self.call(self.rwp, "patch", f"/api/v1/users/{person.pk}/", {"name": "After"}))
        entries = AuditLog.objects.filter(action="user_updated")
        old = {entry.society_id: entry.old_values["name"] for entry in entries}
        self.assertEqual(set(old), {self.green.pk, self.blue.pk})
        self.assertNotIn("Their Blue Name", old.values())

    def test_dates_are_the_societys_own_days(self):
        self.green.settings = {**self.green.settings, "timezone": "Pacific/Honolulu"}
        self.green.save(update_fields=["settings"])
        moment = dt.datetime(2026, 6, 1, 20, tzinfo=dt.UTC)
        with mock.patch("django.utils.timezone.now", return_value=moment):
            self.entry(self.green, "probe")
        for user, query in ((self.admin, ""), (self.rwp, f"&society_id={self.green.pk}")):
            found = self.ids(user, f"audit-logs/?action=probe&from_date=2026-06-01&to_date=2026-06-01{query}")
            self.assertEqual(len(found), 1)

    def test_rwp_filters_by_a_deactivated_society(self):
        self.blue.is_active = False
        self.blue.save(update_fields=["is_active"])
        self.assertEqual(self.ids(self.rwp, f"{LOGS}&society_id={self.blue.pk}"), {self.blue_entry.pk})
        self.get(self.rwp, f"activity-logs/?society_id={self.blue.pk}")
        self.get(self.admin, f"audit-logs/?society_id={self.blue.pk}", 404)

    def test_a_wrong_sign_in_code_is_recorded(self):
        self.owner.phone_verified_at = timezone.now()
        self.owner.save()
        sent = self.call(None, "post", "/api/v1/auth/send-otp/", {"phone": self.owner.phone})
        challenge = sent.json()["data"]["challengeId"]
        body = {"challenge_id": challenge, "code": "000000"}
        with mock.patch("smly_apps.accounts.otp.OtpService._hash", return_value="other"):
            for _ in range(settings.OTP_MAX_ATTEMPTS + 3):
                self.call(None, "post", "/api/v1/auth/verify-otp/", body)
        failed = AuditLog.objects.filter(action="login_failed", entity_id=str(self.owner.pk))
        self.assertEqual(failed.count(), settings.OTP_MAX_ATTEMPTS)


class BackupHealthTests(Folders, LogTestCase):
    def fake_dump(self):
        return mock.patch("smly_apps.system.backup.run._dump", lambda alias, writer: writer.write(b"dump"))

    def status(self):
        return self.data(self.call(self.rwp, "get", URL))

    def dashboard(self):
        return self.data(self.call(self.rwp, "get", f"{SUPER}dashboard/"))["backup"]

    def test_missing_files_and_a_bad_key_show(self):
        with self.fake_dump():
            run = back_up()
        self.assertEqual((self.status()["filesMissing"], self.status()["keyUsable"]), (False, True))
        (self.backups / run.files[0]).rename(self.backups / "elsewhere")
        self.assertEqual((self.status()["filesMissing"], self.status()["copiesKept"]), (True, 0))
        with self.settings(BACKUP_KEYS=["short"]):
            self.assertFalse(self.dashboard()["keyUsable"])

    def test_the_dashboard_says_when_backups_are_off(self):
        with self.settings(BACKUP_DIR=""):
            self.assertEqual(
                self.dashboard(),
                {"configured": False, "keyUsable": True, "overdue": True, "filesMissing": False, "copiesKept": 0},
            )

    def test_a_folder_that_cannot_be_made_is_recorded_and_told(self):
        blocker = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, blocker)
        (blocker / "file").write_text("x")
        with self.settings(BACKUP_DIR=str(blocker / "file" / "b")), self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(OSError):
                back_up()
        self.assertEqual(BackupRun.objects.get().status, "failed")
        told = Notification.objects.filter(event="backup_failed")
        self.assertEqual([row.user for row in told], [self.rwp])

    def test_a_stopped_run_is_cleared_up(self):
        with self.fake_dump():
            whole = back_up()
            half = back_up()
        # One stopped after writing everything, one part way.
        BackupRun.objects.filter(pk__in=(whole.pk, half.pk)).update(status="running", files=[], size=0)
        default, archive, files = half.files
        (self.backups / files).unlink()
        (self.backups / archive).rename(self.backups / f"{archive}.part")
        with self.fake_dump():
            latest = back_up()
        whole.refresh_from_db()
        half.refresh_from_db()
        self.assertEqual((whole.status, len(whole.files)), ("completed", 3))
        self.assertEqual((half.status, half.error_type), ("failed", "Interrupted"))
        left = sorted(path.name for path in self.backups.iterdir())
        self.assertEqual(left, sorted([*whole.files, *latest.files]))
