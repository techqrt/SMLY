"""The gaps of the M16 break tests."""
from django.core.files.uploadedfile import SimpleUploadedFile

from smly.constants import Roles
from smly_apps.documents.models import Document
from smly_apps.documents.tests.test_documents import BASE, PDF, DocumentTestCase
from smly_apps.notifications.models import Notification, NotificationDelivery
from smly_apps.testsupport.factories import access_token_for, make_member
from smly_apps.visitors.tests.test_visitors import client_for


class DocumentSafeguardTests(DocumentTestCase):
    def inbox(self, user) -> list:
        rows = Notification.objects.filter(user=user, hidden_at__isnull=True).order_by("pk")
        return [(row.event, row.title) for row in rows]

    def send(self, expected, key="", **changes):
        body = {
            "society_id": self.green.pk, "category_id": self.category, "title": "Deed",
            "admins_only": "false", "file": SimpleUploadedFile("deed.pdf", PDF), **changes,
        }
        body = {name: value for name, value in body.items() if value is not None}
        headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
        with self.captureOnCommitCallbacks(execute=True):
            response = client_for(access_token_for(self.admin)).post(BASE, body, format="multipart", **headers)
        return self.data(response, expected)

    def test_a_hidden_archived_or_redirected_document_is_not_announced(self):
        self.device(self.tenant, "phone-t")
        for change in ({"admins_only": True}, None, {"wing_ids": "west"}):
            pk = self.upload()["documentId"]
            if change is None:
                self.doc(self.admin, "delete", f"{pk}/")
            else:
                if change.get("wing_ids"):
                    wing = type(self.wing).objects.create(
                        society=self.green, building=self.flat.building, name="West"
                    )
                    change = {"wing_ids": [wing.pk]}
                self.doc(self.admin, "patch", f"{pk}/", change)
            self.assertEqual(self.inbox(self.tenant), [])
        statuses = NotificationDelivery.objects.values_list("status", flat=True)
        self.assertEqual(set(statuses), {"skipped"})

    def test_admins_only_has_to_be_sent_once(self):
        self.send(400, admins_only=None)
        self.send(400, admins_only=None, admin_only="true")
        self.send(400, admins_only="")
        self.send(400, admins_only=["true", "false"])
        self.assertEqual(Document.objects.count(), 0)

    def test_the_uploader_is_named_as_this_society_typed_them(self):
        make_member(self.admin, Roles.society_admin, self.blue)
        type(self.admin).objects.filter(pk=self.admin.pk).update(name="BlueSecretName")
        self.assertNotIn("BlueSecretName", str(self.upload()))

    def test_a_double_press_uploads_once(self):
        first = self.send(201, key="d1")
        self.assertEqual(self.send(200, key="d1")["documentId"], first["documentId"])
        self.send(409, key="d1", title="Another")
        self.send(409, key="d1", file=SimpleUploadedFile("deed.pdf", PDF + b"changed"))
        self.assertEqual(self.told(self.tenant), ["document_published"])

    def test_residents_see_only_categories_with_something_for_them(self):
        def seen():
            return self.doc(self.tenant, "get", "categories/")["totalCount"]

        self.upload(admins_only="true")
        self.assertEqual(seen(), 0)
        self.upload()
        self.assertEqual(seen(), 1)

    def test_making_it_public_can_be_announced(self):
        pk = self.upload(admins_only="true")["documentId"]
        self.doc(self.admin, "patch", f"{pk}/", {"admins_only": False, "notify": True})
        self.assertEqual(self.inbox(self.tenant), [("document_published", "Bylaws 2026")])
        self.doc(self.admin, "patch", f"{pk}/", {"title": "New rules", "notify": True})
        self.assertEqual(self.inbox(self.tenant)[-1], ("document_updated", "Updated: New rules"))

    def test_a_new_version_archives_the_old(self):
        old = self.upload()["documentId"]
        new = self.upload(replaces_id=old)["documentId"]
        self.assertEqual(self.found(self.tenant), [new])
        self.upload(replaces_id=old, expected=409)
        self.upload(replaces_id=999999, expected=404)
        self.assertEqual(Document.objects.count(), 2)

    def test_an_archived_document_can_be_restored(self):
        pk = self.upload()["documentId"]
        self.doc(self.admin, "post", f"{pk}/restore/", {}, 409)
        self.doc(self.admin, "delete", f"{pk}/")
        self.doc(self.tenant, "post", f"{pk}/restore/", {}, 403)
        self.assertIsNone(self.doc(self.admin, "post", f"{pk}/restore/", {})["archivedAt"])
        self.assertEqual(self.found(self.tenant), [pk])
