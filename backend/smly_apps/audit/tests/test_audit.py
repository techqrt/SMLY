from decimal import Decimal

from django.db import DatabaseError, connection, transaction
from django.test import TestCase

from smly_apps.audit.models import AppendOnlyError, AuditLog
from smly_apps.audit.writer import record_audit
from smly_apps.testsupport.factories import make_society


class AuditTests(TestCase):
    def setUp(self):
        self.society = make_society("Org A", "GREEN")

    def record(self, **values) -> AuditLog:
        return record_audit(action="changed", entity=self.society, society_id=self.society.pk, **values)

    def test_sensitive_values_are_redacted_at_any_depth(self):
        entry = self.record(new_values={"Password": "a", "nested": [{"access_token": "b", "amount": Decimal("1.50")}]})
        entry.refresh_from_db()
        self.assertEqual(
            entry.new_values, {"Password": "[redacted]", "nested": [{"access_token": "[redacted]", "amount": "1.50"}]}
        )

    def test_orm_refuses_changes(self):
        entry = self.record()
        for change in (entry.save, entry.delete, lambda: AuditLog.objects.update(action="x"), AuditLog.objects.all().delete):
            with self.assertRaises(AppendOnlyError):
                change()

    def test_database_refuses_changes(self):
        self.record()
        for sql in ("UPDATE audit_logs SET action = 'x'", "DELETE FROM audit_logs"):
            with self.subTest(sql=sql), self.assertRaises(DatabaseError), transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(sql)

    def test_rolls_back_with_the_change(self):
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.record()
            raise RuntimeError
        self.assertEqual(AuditLog.objects.count(), 0)
